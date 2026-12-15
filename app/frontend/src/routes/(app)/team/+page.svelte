<script lang="ts">
	import { api, apiUrl } from '#lib/api.ts';
	import DataState from '#lib/components/DataState.svelte';
	import FilterBar from '#lib/components/FilterBar.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import StorePicker from '#lib/components/StorePicker.svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import { ROLE_LABEL, fmtDateTime } from '#lib/format.ts';
	import { useQuery } from '#lib/query.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { toasts } from '#lib/toasts.svelte.ts';
	import type { Person, TeamPage, UserRole } from '#lib/types.ts';

	const PAGE_SIZE = 25;
	const LOGIN_ROLES: UserRole[] = ['admin', 'area_manager', 'store_manager', 'pharmacist', 'viewer'];
	const ROLE_HELP: Record<UserRole, string> = {
		admin: 'Everything, including logins and store access. Always all stores.',
		area_manager: 'Stock, customers and staff across the chosen stores.',
		store_manager: 'Stock, customers and staff of the chosen stores.',
		pharmacist: 'Stock and customers of the chosen stores.',
		viewer: 'Read-only sales and stock. No customer or staff records.'
	};

	const admin = $derived(session.can('users:manage'));
	let search = $state('');
	let role = $state('');
	let login = $state<'' | 'yes' | 'no'>('');

	const scope = $derived({ store_id: filters.storeIds, search, role, login });
	const view = $derived(JSON.stringify(scope));
	let page = $derived((void view, 1));

	const query = useQuery<TeamPage>(() => apiUrl('/team', { ...scope, page, page_size: PAGE_SIZE }));
	const data = $derived(query.data);
	const storeName = $derived(new Map(session.stores.map((s) => [s.id, s.name])));

	function accessText(p: Person): string {
		if (p.all_stores) return 'All stores';
		const ids = p.store_ids ?? [];
		if (ids.length <= 2) return ids.map((id) => storeName.get(id) ?? `#${id}`).join(', ') || 'No stores';
		return `${ids.length} stores`;
	}

	// ---- create or edit a login ----
	let editing = $state<Person | null>(null);
	let open = $state(false);
	let formRole = $state<UserRole>('pharmacist');
	let allStores = $state(false);
	let storeIds = $state<number[]>([]);
	let active = $state(true);
	let password = $state('');
	let homeStore = $state<number | ''>('');
	let saving = $state(false);
	let formError = $state('');

	const isMe = $derived(editing?.user_id === session.user?.id);

	function edit(p: Person) {
		editing = p;
		formRole = p.user_role ?? (p.job === 'assistant' || !p.job ? 'viewer' : p.job);
		allStores = p.all_stores ?? formRole === 'admin';
		storeIds = [...(p.store_ids?.length ? p.store_ids : p.home_store_id ? [p.home_store_id] : [])];
		active = p.login_active ?? true;
		homeStore = p.home_store_id ?? '';
		password = formError = '';
		open = true;
	}

	// Moving someone who only sees their own store moves their access with them.
	function moveHome(value: string) {
		const next = value === '' ? '' : Number(value);
		if (next !== '' && storeIds.length === 1 && storeIds[0] === homeStore) storeIds = [next];
		homeStore = next;
	}

	async function save(e: SubmitEvent) {
		e.preventDefault();
		if (!editing) return;
		const all = allStores || formRole === 'admin';
		if (!all && !storeIds.length) {
			formError = 'Choose at least one store, or give access to all stores.';
			return;
		}
		saving = true;
		formError = '';
		const access = { role: formRole, all_stores: all, store_ids: all ? [] : storeIds, is_active: active };
		try {
			const newHome = homeStore === '' ? null : homeStore;
			if (editing.employee_id !== null && newHome !== editing.home_store_id) {
				await api.put(`/team/employees/${editing.employee_id}/home-store`, { store_id: newHome });
			}
			if (editing.user_id === null) {
				await api.post('/team/logins', { ...access, employee_id: editing.employee_id, password });
				toasts.show(`Login created for ${editing.full_name}.`);
			} else {
				await api.put(`/team/logins/${editing.user_id}`, { ...access, password: password || null });
				toasts.show(`Access updated for ${editing.full_name}.`);
			}
			open = false;
			query.reload();
			// Your own stores may have changed.
			if (isMe) await session.load();
		} catch (err) {
			formError = (err as Error).message;
		} finally {
			saving = false;
		}
	}
</script>

<svelte:head><title>Team & access · MediCast</title></svelte:head>

{#if !session.can('staff:read')}
	<div class="card empty">Your role does not include staff records.</div>
{:else}
	<div class="page-header">
		<div>
			<h1>Team & access</h1>
			<p>
				{admin
					? 'Who works where, and which stores each login can see. Changes apply immediately.'
					: 'People based at your stores. Only an administrator can change access.'}
			</p>
		</div>
	</div>

	<FilterBar stores>
		<SearchInput bind:value={search} placeholder="Search name, email or code" />
		<select class="select" bind:value={role} aria-label="Job role">
			<option value="">All roles</option>
			{#each ['admin', 'area_manager', 'store_manager', 'pharmacist', 'assistant', 'viewer'] as const as r (r)}
				<option value={r}>{ROLE_LABEL[r]}</option>
			{/each}
		</select>
		<select class="select" bind:value={login} aria-label="Login">
			<option value="">With and without login</option>
			<option value="yes">Has a login</option>
			<option value="no">No login</option>
		</select>
	</FilterBar>

	<DataState {query}>
		{#if data}
			<div class="card flush">
				<div class="table-wrap">
					<table class="data">
						<thead>
							<tr>
								<th>Person</th>
								<th>Job</th>
								<th>Based at</th>
								<th>Login</th>
								{#if admin}<th>Can see</th><th>Last sign-in</th><th><span class="sr-only">Actions</span></th>{/if}
							</tr>
						</thead>
						<tbody>
							{#each data.items as p (p.employee_id ?? `u${p.user_id}`)}
								<tr class:off={!p.employed || p.login_active === false}>
									<td><strong>{p.full_name}</strong><div class="small muted">{p.code ? `${p.code} · ` : ''}{p.email}</div></td>
									<td class="small">{p.job ? ROLE_LABEL[p.job] : '—'}</td>
									<td class="small">{p.home_store ?? (p.employee_id === null ? '—' : 'Head office')}</td>
									<td class="small">
										{#if p.user_id === null}<span class="muted">None</span>
										{:else if p.login_active === false}Disabled
										{:else}{p.user_role ? ROLE_LABEL[p.user_role] : 'Yes'}{/if}
									</td>
									{#if admin}
										<td class="small" title={p.all_stores ? '' : (p.store_ids ?? []).map((id) => storeName.get(id)).join(', ')}>
											{p.user_id === null ? '—' : accessText(p)}
										</td>
										<td class="small">{p.user_id === null ? '—' : fmtDateTime(p.last_login_at)}</td>
										<td class="nowrap">
											<button class="btn small" onclick={() => edit(p)}>{p.user_id === null ? 'Create login' : 'Edit access'}</button>
										</td>
									{/if}
								</tr>
							{:else}
								<tr><td colspan="7" class="empty">Nobody matches.</td></tr>
							{/each}
						</tbody>
					</table>
				</div>
				<Pagination bind:page total={data.total} size={PAGE_SIZE} />
			</div>
		{/if}
	</DataState>

	<Modal bind:open title={editing?.user_id === null ? 'Create login' : 'Edit access'} width={520}>
		{#if editing}
			<form class="stack" onsubmit={save}>
				<div>
					<strong>{editing.full_name}</strong>
					<div class="small muted">{editing.email}</div>
				</div>

				{#if editing.employee_id !== null}
					<div class="field">
						<label for="t-home">Based at</label>
						<select id="t-home" class="select" value={homeStore} onchange={(e) => moveHome(e.currentTarget.value)}>
							<option value="">Head office / no single store</option>
							{#each session.stores as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
						</select>
					</div>
				{/if}

				<div class="field">
					<label for="t-role">Login role</label>
					<select id="t-role" class="select" bind:value={formRole} disabled={isMe}>
						{#each LOGIN_ROLES as r (r)}<option value={r}>{ROLE_LABEL[r]}</option>{/each}
					</select>
					<span class="small muted">{ROLE_HELP[formRole]}</span>
				</div>

				{#if formRole !== 'admin'}
					<fieldset>
						<legend>Store access</legend>
						<label class="check"><input type="checkbox" bind:checked={allStores} /> All stores, including ones added later</label>
						{#if !allStores}
							<StorePicker stores={session.stores} bind:selected={storeIds} />
							<div class="small muted">{storeIds.length} selected</div>
						{/if}
					</fieldset>
				{/if}

				<div class="field">
					<label for="t-pass">{editing.user_id === null ? 'Temporary password' : 'New password (leave empty to keep)'}</label>
					<input
						id="t-pass"
						class="input"
						type="password"
						autocomplete="new-password"
						minlength="8"
						maxlength="128"
						required={editing.user_id === null}
						bind:value={password}
					/>
				</div>

				{#if editing.user_id !== null}
					<label class="check"><input type="checkbox" bind:checked={active} disabled={isMe} /> Login is active</label>
				{/if}

				{#if formError}<p class="error" role="alert">{formError}</p>{/if}
				<div class="form-actions">
					<button type="button" class="btn" onclick={() => (open = false)}>Cancel</button>
					<button class="btn primary" disabled={saving}>{saving ? 'Saving…' : 'Save'}</button>
				</div>
			</form>
		{/if}
	</Modal>
{/if}

<style>
	tr.off td {
		color: var(--ink-3);
	}
	fieldset {
		border: 1px solid var(--border);
		border-radius: var(--radius-sm);
		padding: 10px 12px;
		margin: 0;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	legend {
		font-size: 13px;
		font-weight: 550;
		color: var(--ink-2);
		padding: 0 4px;
	}
	.check {
		display: flex;
		align-items: center;
		gap: 8px;
	}
</style>
