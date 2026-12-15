<script lang="ts">
	import { page } from '$app/state';
	import { apiUrl } from '#lib/api.ts';
	import { bucketTitle, trendChart, COMPARE, SERIES_1 } from '#lib/charts.ts';
	import ChartCard from '#lib/components/ChartCard.svelte';
	import DataState from '#lib/components/DataState.svelte';
	import FilterBar from '#lib/components/FilterBar.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import StatCard from '#lib/components/StatCard.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import { fmtChange, fmtDate, fmtINR, fmtInt, fmtPrice } from '#lib/format.ts';
	import { useQuery } from '#lib/query.svelte.ts';
	import type { DrugDetail } from '#lib/types.ts';

	const query = useQuery<DrugDetail>(() =>
		apiUrl(`/drugs/${encodeURIComponent(page.params.code ?? '')}`, { store_id: filters.storeIds, ...filters.dates })
	);
	const data = $derived(query.data);
	const d = $derived(data?.drug);
	const compare = $derived(data?.previous.units !== null);
	const stockNow = $derived(data?.stores.reduce((sum, s) => sum + s.current_stock, 0) ?? 0);
	const lowStores = $derived(data?.stores.filter((s) => s.status !== 'ok').length ?? 0);
</script>

<svelte:head><title>{d?.name ?? 'Drug'} · MediCast</title></svelte:head>

<a class="back small" href="/drugs"><Icon name="arrow_left" size={14} /> All drugs</a>

<div class="page-header">
	<div>
		<h1>{d?.name ?? page.params.code}</h1>
		{#if d}
			<p>{d.code} · {d.category} · {fmtPrice(d.list_price)} a unit · {d.shelf_life_weeks} weeks shelf life · listed {fmtDate(d.launch_date)}</p>
		{/if}
	</div>
</div>

<FilterBar stores dates />

<DataState {query}>
	{#if data}
		<div class="stack">
			<div class="grid kpis">
				<StatCard label="Units sold" value={fmtInt(data.totals.units ?? 0)} change={fmtChange(data.totals.units, data.previous.units)} hint={compare ? 'vs previous period' : ''} />
				<StatCard label="Sales value" value={fmtINR(data.totals.value ?? 0)} change={fmtChange(data.totals.value, data.previous.value)} />
				<StatCard label="In stock now" value={fmtInt(stockNow)} hint={`across ${data.stores.length} stores`} />
				<StatCard label="Stores low or out" value={fmtInt(lowStores)} />
			</div>

			<ChartCard
				title="Units sold"
				subtitle={`By ${data.period.granularity}, selected stores`}
				config={trendChart(data.trend, 'units', data.period.granularity)}
				columns={['Period', 'This period', ...(compare ? ['Previous period'] : [])]}
				rows={data.trend.map((p) => [
					bucketTitle(p, data.period.granularity),
					fmtInt(p.units),
					...(compare ? [fmtInt(p.prev_units ?? 0)] : [])
				])}
				legend={compare ? [{ label: 'This period', color: SERIES_1 }, { label: 'Previous period', color: COMPARE }] : []}
				height={300}
			/>

			<div class="card flush">
				<div class="card-header"><div><h2>Stock by store</h2><p>Best-selling stores first</p></div></div>
				<div class="table-wrap">
					<table class="data">
						<thead>
							<tr>
								<th>Store</th>
								<th class="num">In stock</th>
								<th class="num">Reorder at</th>
								<th class="num">Units sold</th>
								<th class="num">Days of cover</th>
								<th class="num">Stock-out days</th>
								<th>Status</th>
							</tr>
						</thead>
						<tbody>
							{#each data.stores as r (r.id)}
								<tr>
									<td><a href="/stores/{r.store_code}">{r.store_name}</a></td>
									<td class="num">{fmtInt(r.current_stock)}</td>
									<td class="num">{fmtInt(r.reorder_level)}</td>
									<td class="num">{fmtInt(r.units_period)}</td>
									<td class="num">{r.days_of_cover ?? '—'}</td>
									<td class="num">{r.stockout_days || '—'}</td>
									<td><StatusBadge status={r.status} /></td>
								</tr>
							{:else}
								<tr><td colspan="7" class="empty">Not stocked in your selected stores.</td></tr>
							{/each}
						</tbody>
					</table>
				</div>
			</div>
		</div>
	{/if}
</DataState>
