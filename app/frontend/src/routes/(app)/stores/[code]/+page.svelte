<script lang="ts">
	import { page } from '$app/state';
	import { apiUrl } from '#lib/api.ts';
	import { barChart, bucketTitle, trendChart, COMPARE, SERIES_1, type Measure } from '#lib/charts.ts';
	import ChartCard from '#lib/components/ChartCard.svelte';
	import DataState from '#lib/components/DataState.svelte';
	import FilterBar from '#lib/components/FilterBar.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import StatCard from '#lib/components/StatCard.svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import { ROLE_LABEL, STORE_TYPE_LABEL, fmtChange, fmtDate, fmtINR, fmtInt, fmtMonth } from '#lib/format.ts';
	import { useQuery } from '#lib/query.svelte.ts';
	import type { StoreDetail } from '#lib/types.ts';

	let measure = $state<Measure>('value');

	const query = useQuery<StoreDetail>(() =>
		apiUrl(`/stores/${encodeURIComponent(page.params.code ?? '')}`, { category: filters.categories, ...filters.dates })
	);
	const data = $derived(query.data);
	const s = $derived(data?.store);
	const compare = $derived(data?.previous.units !== null);
	const fmtMeasure = $derived(measure === 'value' ? fmtINR : fmtInt);
	const mapUrl = $derived(
		s ? `https://www.openstreetmap.org/?mlat=${s.latitude}&mlon=${s.longitude}#map=15/${s.latitude}/${s.longitude}` : ''
	);
</script>

<svelte:head><title>{s?.name ?? 'Store'} · MediCast</title></svelte:head>

<a class="back small" href="/stores"><Icon name="arrow_left" size={14} /> All stores</a>

<div class="page-header">
	<div>
		<h1>{s?.name ?? page.params.code}</h1>
		{#if s}<p>{s.code} · {STORE_TYPE_LABEL[s.store_type]} · {s.region} region</p>{/if}
	</div>
</div>

<FilterBar dates categories />

<DataState {query}>
	{#if data && s}
		<div class="stack">
			<div class="grid kpis">
				<StatCard label="Sales value" value={fmtINR(data.totals.value ?? 0)} change={fmtChange(data.totals.value, data.previous.value)} hint={compare ? 'vs previous period' : ''} />
				<StatCard label="Units sold" value={fmtInt(data.totals.units ?? 0)} change={fmtChange(data.totals.units, data.previous.units)} />
				<StatCard label="Low or out of stock now" value={fmtInt(data.stock.low_items)} hint={`of ${fmtInt(data.stock.items)} items`} />
				<StatCard label="Stock-out days" value={fmtInt(data.stock.stockout_days)} hint="in this period" />
				{#if data.customers !== null}<StatCard label="Customers" value={fmtInt(data.customers)} />{/if}
			</div>

			<div class="grid main-side">
				<ChartCard
					title={measure === 'value' ? 'Sales value' : 'Units sold'}
					subtitle={`By ${data.period.granularity}`}
					config={trendChart(data.trend, measure, data.period.granularity, fmtMeasure)}
					columns={['Period', 'This period', ...(compare ? ['Previous period'] : [])]}
					rows={data.trend.map((p) => [
						bucketTitle(p, data.period.granularity),
						fmtMeasure(p[measure]),
						...(compare ? [fmtMeasure(p[`prev_${measure}`] ?? 0)] : [])
					])}
					legend={compare ? [{ label: 'This period', color: SERIES_1 }, { label: 'Previous period', color: COMPARE }] : []}
					height={300}
				>
					{#snippet controls()}
						<div class="segmented" role="group" aria-label="Measure">
							<button aria-pressed={measure === 'value'} onclick={() => (measure = 'value')}>Value</button>
							<button aria-pressed={measure === 'units'} onclick={() => (measure = 'units')}>Units</button>
						</div>
					{/snippet}
				</ChartCard>

				<div class="card">
					<div class="card-header"><h2>Store details</h2></div>
					<dl class="facts">
						<dt>Address</dt><dd>{s.address_line}<br />{s.city}, {s.state} {s.pincode}</dd>
						<dt>Phone</dt><dd>{s.phone}</dd>
						<dt>Location</dt><dd><a href={mapUrl} target="_blank" rel="noopener noreferrer">Open map ↗</a></dd>
						<dt>Supplier lead time</dt><dd>{s.lead_time_days} days</dd>
						<dt>Catchment</dt><dd>{fmtInt(s.catchment_population)} people</dd>
						<dt>Items stocked</dt><dd>{fmtInt(data.stock.items)}</dd>
					</dl>
				</div>
			</div>

			<div class="grid two">
				<ChartCard
					title="Best sellers"
					subtitle="Units sold in this period"
					config={barChart(data.best_sellers.map((x) => x.name), data.best_sellers.map((x) => x.units), 'units')}
					columns={['Drug', 'Units', 'Sales value']}
					rows={data.best_sellers.map((x) => [x.name, fmtInt(x.units), fmtINR(x.value)])}
					empty={!data.best_sellers.length}
					height={300}
				/>
				<div class="card flush">
					<div class="card-header"><div><h2>Monthly summary</h2><p>Within the selected dates</p></div></div>
					<div class="table-wrap history">
						<table class="data">
							<thead><tr><th>Month</th><th class="num">Units</th><th class="num">Sales value</th><th class="num">Closed days</th></tr></thead>
							<tbody>
								{#each data.monthly as m (m.month)}
									<tr>
										<td>{fmtMonth(m.month)}</td>
										<td class="num">{fmtInt(m.units)}</td>
										<td class="num">{fmtINR(m.value)}</td>
										<td class="num">{m.closed_days || '—'}</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				</div>
			</div>

			{#if data.staff}
				<div class="card flush">
					<div class="card-header">
						<div><h2>Staff</h2><p>{data.staff.length} people based at this store</p></div>
						<a class="small" href="/team">Team & access →</a>
					</div>
					<div class="table-wrap">
						<table class="data">
							<thead><tr><th>Name</th><th>Role</th><th>Email</th><th>Phone</th><th>Since</th></tr></thead>
							<tbody>
								{#each data.staff as e (e.id)}
									<tr>
										<td><strong>{e.full_name}</strong><div class="small muted">{e.code}</div></td>
										<td>{ROLE_LABEL[e.role]}</td>
										<td class="small">{e.email}</td>
										<td class="small nowrap">{e.phone}</td>
										<td class="small">{fmtDate(e.hired_on)}</td>
									</tr>
								{:else}
									<tr><td colspan="5" class="empty">No staff are based here.</td></tr>
								{/each}
							</tbody>
						</table>
					</div>
				</div>
			{/if}
		</div>
	{/if}
</DataState>

<style>
	.history {
		max-height: 340px;
		overflow-y: auto;
	}
</style>
