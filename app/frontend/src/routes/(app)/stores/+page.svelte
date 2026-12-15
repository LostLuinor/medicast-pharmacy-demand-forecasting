<script lang="ts">
	import { apiUrl } from '#lib/api.ts';
	import DataState from '#lib/components/DataState.svelte';
	import FilterBar from '#lib/components/FilterBar.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import { STORE_TYPE_LABEL, fmtChange, fmtDate, fmtINR, fmtInt } from '#lib/format.ts';
	import { useQuery } from '#lib/query.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { StoreSummary, StoreType } from '#lib/types.ts';

	let search = $state('');
	let region = $state('');
	let type = $state<StoreType | ''>('');
	let sort = $state<'name' | 'value' | 'low'>('name');

	const query = useQuery<{ items: StoreSummary[] }>(() => apiUrl('/stores', { store_id: filters.storeIds, ...filters.dates }));
	const regions = $derived([...new Set(session.stores.map((s) => s.region))].sort());
	const shown = $derived.by(() => {
		const q = search.trim().toLowerCase();
		const list = (query.data?.items ?? []).filter(
			(s) =>
				(!region || s.region === region) &&
				(!type || s.store_type === type) &&
				(!q || `${s.name} ${s.code} ${s.city} ${s.state}`.toLowerCase().includes(q))
		);
		if (sort === 'value') return list.toSorted((a, b) => b.value - a.value);
		if (sort === 'low') return list.toSorted((a, b) => b.low_items - a.low_items);
		return list;
	});
</script>

<svelte:head><title>Stores · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Stores</h1>
		<p>
			{session.stores.length} {session.stores.length === 1 ? 'store' : 'stores'} you can access · sales from
			{fmtDate(filters.dates.from)} to {fmtDate(filters.dates.to)}
		</p>
	</div>
</div>

<FilterBar stores dates>
	<SearchInput bind:value={search} placeholder="Search store, city or code" />
	{#if regions.length > 1}
		<select class="select" bind:value={region} aria-label="Region">
			<option value="">All regions</option>
			{#each regions as r (r)}<option value={r}>{r}</option>{/each}
		</select>
	{/if}
	<select class="select" bind:value={type} aria-label="Store type">
		<option value="">All types</option>
		{#each Object.entries(STORE_TYPE_LABEL) as [k, l] (k)}<option value={k}>{l}</option>{/each}
	</select>
	<select class="select" bind:value={sort} aria-label="Sort by">
		<option value="name">Sort: region and name</option>
		<option value="value">Sort: highest sales</option>
		<option value="low">Sort: most low stock</option>
	</select>
</FilterBar>

<DataState {query}>
	<div class="cards">
		{#each shown as s (s.id)}
			{@const change = fmtChange(s.units, s.prev_units)}
			<a class="card store" href="/stores/{s.code}">
				<div class="top">
					<div>
						<h2>{s.name}</h2>
						<div class="small muted"><Icon name="pin" size={12} /> {s.city}, {s.state} · {s.region}</div>
					</div>
					<span class="type">{STORE_TYPE_LABEL[s.store_type]}</span>
				</div>
				<dl>
					<div><dt>Sales</dt><dd>{fmtINR(s.value)}</dd></div>
					<div>
						<dt>Units</dt>
						<dd>{fmtInt(s.units)} {#if change}<span class="ch {change.dir}">{change.text}</span>{/if}</dd>
					</div>
					<div><dt>Low / out</dt><dd>{fmtInt(s.low_items)} <span class="muted small">of {fmtInt(s.items)}</span></dd></div>
					<div><dt>Staff</dt><dd>{s.staff}</dd></div>
				</dl>
			</a>
		{:else}
			<div class="card empty">No stores match.</div>
		{/each}
	</div>
</DataState>

<style>
	.cards {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr));
		gap: 16px;
	}
	.store {
		display: flex;
		flex-direction: column;
		gap: 14px;
		color: inherit;
		text-decoration: none;
		transition: border-color 0.15s;
	}
	.store:hover {
		border-color: var(--brand);
		text-decoration: none;
	}
	.top {
		display: flex;
		justify-content: space-between;
		gap: 10px;
		align-items: flex-start;
	}
	.top h2 {
		margin-bottom: 3px;
	}
	.type {
		font-size: 12px;
		padding: 2px 8px;
		border-radius: 999px;
		background: var(--surface-2);
		border: 1px solid var(--border);
		white-space: nowrap;
	}
	dl {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 10px;
		margin: 0;
	}
	dt {
		font-size: 12px;
		color: var(--ink-2);
	}
	dd {
		margin: 2px 0 0;
		font-weight: 600;
	}
	.ch {
		font-size: 11.5px;
		font-weight: 600;
	}
	.ch.up {
		color: var(--good-ink);
	}
	.ch.down {
		color: var(--critical-ink);
	}
	.ch.flat {
		color: var(--ink-2);
	}
</style>
