<script lang="ts">
	import { api, apiUrl } from '#lib/api.ts';
	import { barChart } from '#lib/charts.ts';
	import ChartCard from '#lib/components/ChartCard.svelte';
	import DataState from '#lib/components/DataState.svelte';
	import FilterBar from '#lib/components/FilterBar.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import StatCard from '#lib/components/StatCard.svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import { fmtDate, fmtInt } from '#lib/format.ts';
	import { useQuery } from '#lib/query.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { toasts } from '#lib/toasts.svelte.ts';
	import type { CustomerPage, Gender } from '#lib/types.ts';

	const PAGE_SIZE = 25;
	const YEAR = new Date().getFullYear();
	const GENDER_LABEL: Record<Gender, string> = { female: 'Female', male: 'Male', other: 'Other' };
	const AGE_BANDS = ['0-24', '25-34', '35-44', '45-54', '55-64', '65+'];
	const bandLabel = (b: string) => (b === '0-24' ? 'Under 25' : b.replace('-', '–'));

	let search = $state('');
	let gender = $state<Gender | ''>('');
	let age = $state('');
	let joinedFrom = $state('');
	let joinedTo = $state('');
	let sort = $state<'newest' | 'oldest' | 'name' | 'age'>('newest');

	const scope = $derived({
		store_id: filters.storeIds,
		search,
		gender,
		age,
		joined_from: joinedFrom,
		joined_to: joinedTo,
		sort
	});
	const view = $derived(JSON.stringify(scope));
	let page = $derived((void view, 1));

	const query = useQuery<CustomerPage>(() => apiUrl('/customers', { ...scope, page, page_size: PAGE_SIZE }));
	const data = $derived(query.data);
	const pct = (n: number, total: number) => (total ? `${Math.round((n / total) * 100)}%` : '—');

	// ---- add customer ----
	let open = $state(false);
	let saving = $state(false);
	let formError = $state('');
	const blank = () => {
		const storeId =
			filters.storeIds.length === 1 ? filters.storeIds[0] : (session.user?.home_store_id ?? session.stores[0]?.id);
		return {
			full_name: '',
			phone: '',
			email: '',
			gender: '' as Gender | '',
			birth_year: null as number | null,
			city: session.stores.find((s) => s.id === storeId)?.city ?? '',
			store_id: storeId
		};
	};
	let form = $state(blank());

	function openAdd() {
		form = blank();
		formError = '';
		open = true;
	}

	async function save(e: SubmitEvent) {
		e.preventDefault();
		saving = true;
		formError = '';
		try {
			const added = await api.post<{ code: string; full_name: string }>('/customers', {
				...form,
				email: form.email.trim() || null,
				gender: form.gender || null,
				city: form.city.trim() || null
			});
			toasts.show(`${added.full_name} added as ${added.code}.`);
			open = false;
			query.reload();
		} catch (err) {
			formError = (err as Error).message;
		} finally {
			saving = false;
		}
	}
</script>

<svelte:head><title>Customers · MediCast</title></svelte:head>

{#if !session.can('customers:read')}
	<div class="card empty">Your role does not include customer records.</div>
{:else}
	<div class="page-header">
		<div>
			<h1>Customers</h1>
			<p>Registered customers of your selected stores</p>
		</div>
		{#if session.can('customers:write')}
			<button class="btn primary" onclick={openAdd}><Icon name="plus" size={16} /> Add customer</button>
		{/if}
	</div>

	<FilterBar stores>
		<SearchInput bind:value={search} placeholder="Search name, code or phone" />
		<select class="select" bind:value={gender} aria-label="Gender">
			<option value="">All genders</option>
			{#each Object.entries(GENDER_LABEL) as [g, l] (g)}<option value={g}>{l}</option>{/each}
		</select>
		<select class="select" bind:value={age} aria-label="Age group">
			<option value="">All ages</option>
			{#each AGE_BANDS as b (b)}<option value={b}>{bandLabel(b)}</option>{/each}
		</select>
		<span class="joined">
			Joined <input class="input" type="date" aria-label="Joined from" max={joinedTo || undefined} bind:value={joinedFrom} />
			to <input class="input" type="date" aria-label="Joined to" min={joinedFrom || undefined} bind:value={joinedTo} />
		</span>
	</FilterBar>

	<DataState {query}>
		{#if data}
			<div class="stack">
				<div class="grid kpis">
					<StatCard label="Customers" value={fmtInt(data.stats.total)} hint="matching the filters" />
					<StatCard label="Median age" value={data.stats.median_age ? `${data.stats.median_age} yrs` : '—'} />
					<StatCard label="Female / male" value={`${pct(data.stats.female, data.stats.total)} / ${pct(data.stats.male, data.stats.total)}`} />
					<StatCard label="Have an email" value={pct(data.stats.with_email, data.stats.total)} hint={`${fmtInt(data.stats.with_email)} customers`} />
				</div>

				<div class="grid two">
					<ChartCard
						title="Age groups"
						config={barChart(data.stats.age_bands.map((b) => bandLabel(b.band)), data.stats.age_bands.map((b) => b.count), 'customers', { horizontal: false })}
						columns={['Age', 'Customers']}
						rows={data.stats.age_bands.map((b) => [bandLabel(b.band), fmtInt(b.count)])}
						empty={!data.stats.total}
						height={220}
					/>
					<ChartCard
						title="Gender"
						config={barChart(Object.values(GENDER_LABEL), [data.stats.female, data.stats.male, data.stats.other], 'customers')}
						columns={['Gender', 'Customers']}
						rows={[['Female', fmtInt(data.stats.female)], ['Male', fmtInt(data.stats.male)], ['Other', fmtInt(data.stats.other)]]}
						empty={!data.stats.total}
						height={220}
					/>
				</div>

				<div class="card flush">
					<div class="card-header">
						<div><h2>Customer list</h2></div>
						<select class="select" bind:value={sort} aria-label="Sort by">
							<option value="newest">Newest first</option>
							<option value="oldest">Oldest first</option>
							<option value="name">Name A–Z</option>
							<option value="age">Youngest first</option>
						</select>
					</div>
					<div class="table-wrap">
						<table class="data">
							<thead>
								<tr><th>Customer</th><th>Phone</th><th>Email</th><th>Gender</th><th class="num">Age</th><th>City</th><th>Home store</th><th>Joined</th></tr>
							</thead>
							<tbody>
								{#each data.items as c (c.id)}
									<tr>
										<td><strong>{c.full_name}</strong><div class="small muted">{c.code}</div></td>
										<td class="nowrap">{c.phone ?? '—'}</td>
										<td class="small">{c.email ?? '—'}</td>
										<td>{c.gender ? GENDER_LABEL[c.gender] : '—'}</td>
										<td class="num">{c.birth_year ? YEAR - c.birth_year : '—'}</td>
										<td>{c.city ?? '—'}</td>
										<td class="small">{c.store_name}</td>
										<td class="small nowrap">{fmtDate(c.registered_on)}</td>
									</tr>
								{:else}
									<tr><td colspan="8" class="empty">No customers match.</td></tr>
								{/each}
							</tbody>
						</table>
					</div>
					<Pagination bind:page total={data.total} size={PAGE_SIZE} />
				</div>
			</div>
		{/if}
	</DataState>

	<Modal bind:open title="Add customer" width={560}>
		<form class="form" onsubmit={save}>
			<div class="field span2">
				<label for="c-name">Full name *</label>
				<input id="c-name" class="input" bind:value={form.full_name} required minlength="2" maxlength="120" />
			</div>
			<div class="field">
				<label for="c-phone">Mobile number *</label>
				<input id="c-phone" class="input" type="tel" placeholder="98765 43210" bind:value={form.phone} required maxlength="20" />
			</div>
			<div class="field">
				<label for="c-email">Email</label>
				<input id="c-email" class="input" type="email" bind:value={form.email} maxlength="255" />
			</div>
			<div class="field">
				<label for="c-gender">Gender</label>
				<select id="c-gender" class="select" bind:value={form.gender}>
					<option value="">Prefer not to say</option>
					{#each Object.entries(GENDER_LABEL) as [g, l] (g)}<option value={g}>{l}</option>{/each}
				</select>
			</div>
			<div class="field">
				<label for="c-year">Birth year</label>
				<input id="c-year" class="input" type="number" min="1900" max={YEAR} bind:value={form.birth_year} />
			</div>
			<div class="field">
				<label for="c-city">City</label>
				<input id="c-city" class="input" bind:value={form.city} maxlength="80" />
			</div>
			<div class="field">
				<label for="c-store">Home store *</label>
				<select id="c-store" class="select" bind:value={form.store_id} required>
					{#each session.stores as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
				</select>
			</div>
			{#if formError}<p class="error span2" role="alert">{formError}</p>{/if}
			<div class="form-actions span2">
				<button type="button" class="btn" onclick={() => (open = false)}>Cancel</button>
				<button class="btn primary" disabled={saving}>{saving ? 'Saving…' : 'Add customer'}</button>
			</div>
		</form>
	</Modal>
{/if}

<style>
	.joined {
		display: inline-flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px;
		color: var(--ink-2);
		font-size: 13px;
	}
	.form {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 14px;
	}
	.span2 {
		grid-column: 1 / -1;
	}
	@media (max-width: 520px) {
		.form {
			grid-template-columns: 1fr;
		}
	}
</style>
