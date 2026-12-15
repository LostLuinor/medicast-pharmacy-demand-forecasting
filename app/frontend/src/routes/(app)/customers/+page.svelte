<script lang="ts">
	import Chart from '#lib/components/Chart.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import StatCard from '#lib/components/StatCard.svelte';
	import { addCustomer } from '#lib/api.ts';
	import { barChart } from '#lib/charts.ts';
	import { fmtDate, fmtInt } from '#lib/format.ts';
	import { inScope } from '#lib/scope.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { Customer, Gender } from '#lib/types.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const PAGE_SIZE = 25;
	const YEAR = new Date().getFullYear();
	const AGE_BANDS = [
		{ label: 'Under 25', min: 0, max: 24 },
		{ label: '25–34', min: 25, max: 34 },
		{ label: '35–44', min: 35, max: 44 },
		{ label: '45–54', min: 45, max: 54 },
		{ label: '55–64', min: 55, max: 64 },
		{ label: '65+', min: 65, max: 200 }
	];
	const GENDER_LABEL: Record<Gender, string> = { female: 'Female', male: 'Male', other: 'Other' };

	let added = $state<Customer[]>([]);
	let search = $state('');
	let gender = $state<Gender | ''>('');
	let page = $state(1);

	const storeById = $derived(new Map(data.stores.map((s) => [s.id, s])));
	const all = $derived(inScope([...data.customers, ...added], session.storeId));
	const age = (c: Customer) => (c.birth_year ? YEAR - c.birth_year : null);

	const filtered = $derived.by(() => {
		const q = search.trim().toLowerCase();
		return all
			.filter(
				(c) =>
					(!gender || c.gender === gender) &&
					(!q ||
						c.full_name.toLowerCase().includes(q) ||
						c.code.toLowerCase().includes(q) ||
						(c.phone ?? '').replace(/\s/g, '').includes(q.replace(/\s/g, '')))
			)
			.sort((a, b) => b.id - a.id);
	});
	const pageRows = $derived(filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE));

	$effect(() => {
		void [search, gender, session.storeId];
		page = 1;
	});

	// ---- stats ----
	const ages = $derived(all.map(age).filter((a): a is number => a !== null).sort((a, b) => a - b));
	const medianAge = $derived(ages.length ? ages[Math.floor(ages.length / 2)] : 0);
	const genderCounts = $derived(
		(['female', 'male', 'other'] as const).map((g) => [g, all.filter((c) => c.gender === g).length] as const)
	);
	const withEmail = $derived(all.filter((c) => c.email).length);
	const pct = (n: number) => (all.length ? `${Math.round((n / all.length) * 100)}%` : '—');

	const ageChart = $derived(
		barChart(
			AGE_BANDS.map((b) => b.label),
			AGE_BANDS.map((b) => ages.filter((a) => a >= b.min && a <= b.max).length),
			'Customers',
			{ horizontal: false }
		)
	);
	const genderChart = $derived(
		barChart(
			genderCounts.map(([g]) => GENDER_LABEL[g]),
			genderCounts.map(([, n]) => n),
			'Customers'
		)
	);

	// ---- add customer ----
	let open = $state(false);
	let saving = $state(false);
	let formError = $state('');
	let justAdded = $state<Customer | null>(null);
	const blank = () => ({
		full_name: '',
		phone: '',
		email: '',
		gender: '' as Gender | '',
		birth_year: '' as number | '',
		city: storeById.get(session.storeId ?? -1)?.city ?? '',
		store_id: session.storeId ?? session.user?.store_id ?? data.stores[0]?.id
	});
	let form = $state(blank());

	function openAdd() {
		form = blank();
		formError = '';
		open = true;
	}

	async function save(e: SubmitEvent) {
		e.preventDefault();
		const phone = form.phone.replace(/\D/g, '').replace(/^91(?=\d{10}$)/, '');
		if (!/^[6-9]\d{9}$/.test(phone)) {
			formError = 'Enter a valid 10-digit Indian mobile number.';
			return;
		}
		if (form.birth_year !== '' && (form.birth_year < 1900 || form.birth_year > YEAR)) {
			formError = `Birth year must be between 1900 and ${YEAR}.`;
			return;
		}
		saving = true;
		try {
			const c = await addCustomer({
				full_name: form.full_name.trim(),
				phone: `+91 ${phone}`,
				email: form.email.trim() || null,
				gender: form.gender || null,
				birth_year: form.birth_year === '' ? null : Number(form.birth_year),
				city: form.city.trim() || null,
				store_id: Number(form.store_id)
			});
			added = [...added, c];
			justAdded = c;
			open = false;
			search = '';
		} finally {
			saving = false;
		}
	}
</script>

<svelte:head><title>Customers · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Customers</h1>
		<p>{session.storeId === null ? 'All stores' : storeById.get(session.storeId)?.name} · registered customers</p>
	</div>
	<button class="btn primary" onclick={openAdd}><Icon name="plus" size={16} /> Add customer</button>
</div>

{#if justAdded}
	<div class="notice" role="status">
		<Icon name="check" size={16} />
		<span><strong>{justAdded.full_name}</strong> added as {justAdded.code}.</span>
		<button class="link" onclick={() => (justAdded = null)}>Dismiss</button>
	</div>
{/if}

<div class="stack">
	<div class="grid kpis">
		<StatCard label="Customers" value={fmtInt(all.length)} hint={added.length ? `${added.length} added this session` : ''} />
		<StatCard label="Median age" value={medianAge ? `${medianAge} yrs` : '—'} />
		<StatCard label="Female / male" value={`${pct(genderCounts[0][1])} / ${pct(genderCounts[1][1])}`} />
		<StatCard label="Have an email" value={pct(withEmail)} hint={`${fmtInt(withEmail)} customers`} />
	</div>

	<div class="grid two">
		<div class="card">
			<div class="card-header"><div><h2>Age groups</h2><p>Customers by age</p></div></div>
			<Chart config={ageChart} height={220} label="Customers by age group" />
		</div>
		<div class="card">
			<div class="card-header"><div><h2>Gender</h2><p>Customers by gender</p></div></div>
			<Chart config={genderChart} height={220} label="Customers by gender" />
		</div>
	</div>

	<div class="card flush">
		<div class="toolbar" style="padding: 16px 16px 0">
			<SearchInput bind:value={search} placeholder="Search name, code or phone" />
			<select class="select" bind:value={gender} aria-label="Gender">
				<option value="">All genders</option>
				{#each Object.entries(GENDER_LABEL) as [g, l] (g)}<option value={g}>{l}</option>{/each}
			</select>
		</div>
		<div class="table-wrap">
			<table class="data">
				<thead>
					<tr>
						<th>Customer</th>
						<th>Phone</th>
						<th>Email</th>
						<th>Gender</th>
						<th class="num">Age</th>
						<th>City</th>
						<th>Home store</th>
						<th>Since</th>
					</tr>
				</thead>
				<tbody>
					{#each pageRows as c (c.id)}
						<tr class:new={added.includes(c)}>
							<td><strong>{c.full_name}</strong><div class="small muted">{c.code}</div></td>
							<td class="nowrap">{c.phone ?? '—'}</td>
							<td class="small">{c.email ?? '—'}</td>
							<td>{c.gender ? GENDER_LABEL[c.gender] : '—'}</td>
							<td class="num">{age(c) ?? '—'}</td>
							<td>{c.city ?? '—'}</td>
							<td class="small">{c.store_id ? storeById.get(c.store_id)?.name : '—'}</td>
							<td class="small nowrap">{fmtDate(c.created_on)}</td>
						</tr>
					{:else}
						<tr><td colspan="8" class="empty">No customers match.</td></tr>
					{/each}
				</tbody>
			</table>
		</div>
		<Pagination bind:page total={filtered.length} size={PAGE_SIZE} />
	</div>
</div>

<Modal bind:open title="Add customer" width={560}>
	<form class="form" onsubmit={save}>
		<div class="field span2">
			<label for="c-name">Full name *</label>
			<input id="c-name" class="input" bind:value={form.full_name} required maxlength="120" />
		</div>
		<div class="field">
			<label for="c-phone">Mobile number *</label>
			<input id="c-phone" class="input" type="tel" placeholder="98765 43210" bind:value={form.phone} required />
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
			<select id="c-store" class="select" bind:value={form.store_id} disabled={!session.isAdmin} required>
				{#each data.stores as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
			</select>
		</div>
		{#if formError}<p class="error span2" role="alert">{formError}</p>{/if}
		<div class="actions span2">
			<button type="button" class="btn" onclick={() => (open = false)}>Cancel</button>
			<button class="btn primary" disabled={saving}>{saving ? 'Saving…' : 'Add customer'}</button>
		</div>
	</form>
</Modal>

<style>
	.form {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 14px;
	}
	.span2 {
		grid-column: 1 / -1;
	}
	.actions {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
	}
	.error {
		margin: 0;
		padding: 8px 10px;
		border-radius: var(--radius-sm);
		background: var(--critical-soft);
		color: var(--critical-ink);
		font-size: 13px;
	}
	.notice {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 10px 14px;
		margin-bottom: 16px;
		border-radius: var(--radius);
		background: var(--good-soft);
		color: var(--good-ink);
	}
	.notice .link {
		margin-left: auto;
		border: 0;
		background: none;
		color: inherit;
		text-decoration: underline;
		cursor: pointer;
	}
	.nowrap {
		white-space: nowrap;
	}
	tr.new td {
		background: var(--good-soft);
	}
</style>
