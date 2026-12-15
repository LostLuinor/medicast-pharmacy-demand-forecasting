<script lang="ts">
	import { apiUrl } from '#lib/api.ts';
	import DataState from '#lib/components/DataState.svelte';
	import FilterBar from '#lib/components/FilterBar.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import { fmtDate, fmtINR, fmtInt, fmtPrice } from '#lib/format.ts';
	import { useQuery } from '#lib/query.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { DrugRow } from '#lib/types.ts';

	const PAGE_SIZE = 25;
	let search = $state('');
	let sort = $state<'sold' | 'value' | 'name' | 'price' | 'low'>('sold');

	const scope = $derived({ store_id: filters.storeIds, category: filters.categories, search, sort, ...filters.dates });
	const view = $derived(JSON.stringify(scope));
	let page = $derived((void view, 1));

	const query = useQuery<{ total: number; items: DrugRow[] }>(() =>
		apiUrl('/drugs', { ...scope, page, page_size: PAGE_SIZE })
	);
	const data = $derived(query.data);
	const single = $derived(filters.storeIds.length === 1 || session.stores.length === 1);
</script>

<svelte:head><title>Drugs · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Drugs</h1>
		<p>Catalogue with sales from {fmtDate(filters.dates.from)} to {fmtDate(filters.dates.to)} and stock in your selected stores.</p>
	</div>
</div>

<FilterBar stores dates categories>
	<SearchInput bind:value={search} placeholder="Search drug name or code" />
	<select class="select" bind:value={sort} aria-label="Sort by">
		<option value="sold">Sort: most sold</option>
		<option value="value">Sort: highest sales value</option>
		<option value="low">Sort: low in most stores</option>
		<option value="name">Sort: name A–Z</option>
		<option value="price">Sort: highest price</option>
	</select>
</FilterBar>

<DataState {query}>
	{#if data}
		<div class="card flush">
			<div class="table-wrap">
				<table class="data">
					<thead>
						<tr>
							<th>Drug</th>
							<th>Category</th>
							<th class="num">List price</th>
							<th class="num">Shelf life</th>
							{#if single}
								<th class="num">In stock</th>
								<th>Status</th>
							{:else}
								<th class="num">Stores stocking</th>
								<th class="num">Total stock</th>
								<th class="num">Low or out in</th>
							{/if}
							<th class="num">Units sold</th>
							<th class="num">Sales value</th>
						</tr>
					</thead>
					<tbody>
						{#each data.items as d (d.id)}
							<tr>
								<td><a href="/drugs/{d.code}"><strong>{d.name}</strong></a><div class="small muted">{d.code}</div></td>
								<td class="small">{d.category}</td>
								<td class="num">{fmtPrice(d.list_price)}</td>
								<td class="num">{d.shelf_life_weeks} wk</td>
								{#if single}
									<td class="num">{d.stores_stocking ? fmtInt(d.total_stock) : '—'}</td>
									<td>{#if d.only_status}<StatusBadge status={d.only_status} />{:else}<span class="muted small">Not stocked</span>{/if}</td>
								{:else}
									<td class="num">{d.stores_stocking}</td>
									<td class="num">{d.stores_stocking ? fmtInt(d.total_stock) : '—'}</td>
									<td class="num">{d.low_stores ? `${d.low_stores} stores` : '—'}</td>
								{/if}
								<td class="num">{d.units_period ? fmtInt(d.units_period) : '—'}</td>
								<td class="num">{d.value_period ? fmtINR(d.value_period) : '—'}</td>
							</tr>
						{:else}
							<tr><td colspan="9" class="empty">No drugs match.</td></tr>
						{/each}
					</tbody>
				</table>
			</div>
			<Pagination bind:page total={data.total} size={PAGE_SIZE} />
		</div>
	{/if}
</DataState>
