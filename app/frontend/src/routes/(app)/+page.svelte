<script lang="ts">
	import { apiUrl } from '#lib/api.ts';
	import { barChart, bucketTitle, trendChart, COMPARE, SERIES_1, type Measure } from '#lib/charts.ts';
	import ChartCard from '#lib/components/ChartCard.svelte';
	import DataState from '#lib/components/DataState.svelte';
	import FilterBar from '#lib/components/FilterBar.svelte';
	import StatCard from '#lib/components/StatCard.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import { fmtChange, fmtDate, fmtINR, fmtInt } from '#lib/format.ts';
	import { useQuery } from '#lib/query.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { Dashboard, Granularity } from '#lib/types.ts';

	let measure = $state<Measure>('value');
	let granularity = $state<Granularity | 'auto'>('auto');

	const query = useQuery<Dashboard>(() =>
		apiUrl('/dashboard', {
			store_id: filters.storeIds,
			category: filters.categories,
			granularity,
			...filters.dates
		})
	);
	const d = $derived(query.data);
	const k = $derived(d?.kpis);

	const fmtMeasure = $derived(measure === 'value' ? fmtINR : fmtInt);
	const measureName = $derived(measure === 'value' ? 'Sales value' : 'Units sold');
	const compare = $derived(!!d?.period.previous);
	const stockTotal = $derived(k?.stocked || 1);
	const stockBands = $derived(
		k
			? [
					{ status: 'out' as const, n: k.out_of_stock },
					{ status: 'low' as const, n: k.low_stock },
					{ status: 'ok' as const, n: k.stocked - k.low_stock - k.out_of_stock }
				]
			: []
	);
	const storeMax = $derived(Math.max(1, ...(d?.stores.map((s) => s[measure]) ?? [])));
	const rankedStores = $derived([...(d?.stores ?? [])].sort((a, b) => b[measure] - a[measure]));
	let showAllStores = $state(false);
</script>

<svelte:head><title>Dashboard · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Dashboard</h1>
		<p>
			{#if d}{d.store_count} {d.store_count === 1 ? 'store' : 'stores'} · {fmtDate(d.period.from)} – {fmtDate(d.period.to)}
				{#if d.period.previous}· compared with {fmtDate(d.period.previous.from)} – {fmtDate(d.period.previous.to)}{/if}
			{:else}Sales and stock for your stores{/if}
		</p>
	</div>
</div>

<FilterBar stores dates categories />

<DataState {query}>
	{#if d && k}
		<div class="stack">
			<div class="grid kpis">
				<StatCard label="Sales value" value={fmtINR(k.value)} change={fmtChange(k.value, k.prev_value)} hint={compare ? 'vs previous period' : ''} />
				<StatCard label="Units sold" value={fmtInt(k.units)} change={fmtChange(k.units, k.prev_units)} hint={`${fmtInt(k.units / d.period.days)} a day`} />
				<StatCard label="Stock-out days" value={fmtInt(k.stockout_days)} hint="item-days with nothing to sell" />
				<StatCard label="Low or out of stock now" value={fmtInt(k.low_stock + k.out_of_stock)} hint={`of ${fmtInt(k.stocked)} stocked items`} />
				{#if k.customers !== null}
					<StatCard label="Customers" value={fmtInt(k.customers)} hint={`${fmtInt(k.new_customers ?? 0)} joined in this period`} />
				{/if}
			</div>

			<ChartCard
				title={measureName}
				subtitle={`By ${d.period.granularity}`}
				config={trendChart(d.trend, measure, d.period.granularity, fmtMeasure)}
				columns={['Period', 'This period', ...(compare ? ['Previous period'] : [])]}
				rows={d.trend.map((p) => [
					bucketTitle(p, d.period.granularity),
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
					<div class="segmented" role="group" aria-label="Group by">
						{#each ['auto', 'day', 'week', 'month'] as const as g (g)}
							<button aria-pressed={granularity === g} onclick={() => (granularity = g)}>{g[0].toUpperCase() + g.slice(1)}</button>
						{/each}
					</div>
				{/snippet}
			</ChartCard>

			<div class="grid main-side reverse">
				<div class="card">
					<div class="card-header"><div><h2>Stock health</h2><p>{fmtInt(k.stocked)} items right now</p></div></div>
					<div class="meter" aria-hidden="true">
						{#each stockBands as b (b.status)}
							{#if b.n}<span class={b.status} style:flex-grow={b.n / stockTotal}></span>{/if}
						{/each}
					</div>
					<ul class="bands">
						{#each stockBands as b (b.status)}
							<li>
								<a href="/inventory?status={b.status}">
									<StatusBadge status={b.status} />
									<strong class="num">{fmtInt(b.n)}</strong>
									<span class="muted small num">{Math.round((b.n / stockTotal) * 100)}%</span>
								</a>
							</li>
						{/each}
					</ul>
				</div>

				<div class="card flush">
					<div class="card-header">
						<div><h2>Needs attention</h2><p>Out of stock first, then best sellers running low</p></div>
						<a href="/inventory" class="small">View inventory →</a>
					</div>
					<div class="table-wrap">
						<table class="data">
							<thead>
								<tr>
									<th>Drug</th>
									{#if d.store_count > 1}<th>Store</th>{/if}
									<th class="num">In stock</th>
									<th class="num">Days of cover</th>
									<th>Status</th>
								</tr>
							</thead>
							<tbody>
								{#each d.alerts as a (a.id)}
									<tr>
										<td><a href="/drugs/{a.drug_code}">{a.drug_name}</a></td>
										{#if d.store_count > 1}<td class="small">{a.store_name}</td>{/if}
										<td class="num">{fmtInt(a.current_stock)}</td>
										<td class="num">{a.days_of_cover ?? '—'}</td>
										<td><StatusBadge status={a.status} /></td>
									</tr>
								{:else}
									<tr><td colspan="5" class="empty">Everything is in stock.</td></tr>
								{/each}
							</tbody>
						</table>
					</div>
				</div>
			</div>

			<div class="grid two">
				<ChartCard
					title="Top 10 drugs"
					subtitle="Units sold in this period"
					config={barChart(d.top_drugs.map((x) => x.name), d.top_drugs.map((x) => x.units), 'units')}
					columns={['Drug', 'Units', 'Sales value']}
					rows={d.top_drugs.map((x) => [x.name, fmtInt(x.units), fmtINR(x.value)])}
					empty={!d.top_drugs.length}
					height={320}
				/>
				<ChartCard
					title="Top categories"
					subtitle="Units sold in this period"
					config={barChart(d.categories.slice(0, 10).map((x) => x.category), d.categories.slice(0, 10).map((x) => x.units), 'units')}
					columns={['Category', 'Units', 'Sales value']}
					rows={d.categories.map((x) => [x.category, fmtInt(x.units), fmtINR(x.value)])}
					empty={!d.categories.length}
					height={320}
				/>
			</div>

			{#if d.store_count > 1}
				<div class="card flush">
					<div class="card-header">
						<div><h2>Stores compared</h2><p>Ranked by {measureName.toLowerCase()} in this period</p></div>
						{#if d.stores.length > 10}
							<button class="btn small" onclick={() => (showAllStores = !showAllStores)}>
								{showAllStores ? 'Show top 10' : `Show all ${d.stores.length}`}
							</button>
						{/if}
					</div>
					<div class="table-wrap">
						<table class="data">
							<thead>
								<tr>
									<th>Store</th>
									<th class="bar-col">{measureName}</th>
									<th class="num">Units sold</th>
									<th class="num">Sales value</th>
									<th class="num">Units vs previous</th>
								</tr>
							</thead>
							<tbody>
								{#each showAllStores ? rankedStores : rankedStores.slice(0, 10) as s (s.id)}
									{@const change = fmtChange(s.units, s.prev_units)}
									<tr>
										<td><a href="/stores/{s.code}">{s.name}</a></td>
										<td class="bar-col"><span class="bar" style:width="{(s[measure] / storeMax) * 100}%"></span></td>
										<td class="num">{fmtInt(s.units)}</td>
										<td class="num">{fmtINR(s.value)}</td>
										<td class="num {change?.dir ?? ''}">{change?.text ?? '—'}</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				</div>
			{/if}
		</div>
	{/if}
</DataState>

{#if !d && !query.loading && !session.stores.length}<div class="card empty">No stores.</div>{/if}

<style>
	.meter {
		display: flex;
		gap: 2px;
		height: 12px;
		margin-bottom: 14px;
	}
	.meter span {
		flex-basis: 0;
		min-width: 4px;
		border-radius: 3px;
	}
	.meter .out {
		background: var(--critical);
	}
	.meter .low {
		background: var(--warning);
	}
	.meter .ok {
		background: var(--good);
	}
	.bands {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	.bands a {
		display: grid;
		grid-template-columns: 1fr auto 44px;
		align-items: center;
		justify-items: start;
		gap: 10px;
		padding: 8px 6px;
		border-radius: 6px;
		color: inherit;
		text-decoration: none;
	}
	.bands a:hover {
		background: var(--surface-2);
	}
	.bands .num {
		justify-self: end;
	}
	.bar-col {
		width: 36%;
		min-width: 140px;
	}
	.bar {
		display: block;
		height: 10px;
		border-radius: 0 4px 4px 0;
		background: var(--series-1);
	}
</style>
