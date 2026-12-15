<script lang="ts">
	import Chart from '#lib/components/Chart.svelte';
	import StatCard from '#lib/components/StatCard.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { barChart, lineChart } from '#lib/charts.ts';
	import { daysOfCover, fmtChange, fmtINR, fmtInt, stockStatus } from '#lib/format.ts';
	import { RANGES, inScope, stockedBy, sum, weeklyTotals } from '#lib/scope.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	let range = $state<number>(52);

	const store = $derived(data.stores.find((s) => s.id === session.storeId) ?? null);
	const drugById = $derived(new Map(data.drugs.map((d) => [d.id, d])));
	const storeById = $derived(new Map(data.stores.map((s) => [s.id, s])));

	const weeks = $derived(weeklyTotals(inScope(data.storeWeeks, session.storeId)));
	const last4 = $derived(weeks.slice(-4));
	const prev4 = $derived(weeks.slice(-8, -4));
	const units4 = $derived(sum(last4.map((w) => w.units)));
	const value4 = $derived(sum(last4.map((w) => w.value)));

	const inventory = $derived(stockedBy(inScope(data.inventory, session.storeId), data.meta.data_as_of));
	const withStatus = $derived(inventory.map((i) => ({ ...i, status: stockStatus(i), cover: daysOfCover(i) })));
	const outCount = $derived(withStatus.filter((i) => i.status === 'out').length);
	const lowCount = $derived(withStatus.filter((i) => i.status === 'low').length);
	const stockoutDays = $derived(sum(inventory.map((i) => i.stockout_days_28d)));
	const customers = $derived(inScope(data.customers, session.storeId).length);

	const shown = $derived(range === Infinity ? weeks : weeks.slice(-range));
	const trend = $derived(
		lineChart(
			shown.map((w) => w.week),
			shown.map((w) => w.units),
			'Units sold'
		)
	);

	// Top drugs and categories by units sold in the last 28 days.
	const topDrugs = $derived.by(() => {
		const byDrug = new Map<number, number>();
		for (const i of inventory) byDrug.set(i.drug_id, (byDrug.get(i.drug_id) ?? 0) + i.units_28d);
		return [...byDrug.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10);
	});
	const topDrugsChart = $derived(
		barChart(
			topDrugs.map(([id]) => drugById.get(id)?.name ?? ''),
			topDrugs.map(([, u]) => u),
			'Units (28 days)'
		)
	);

	const topCategories = $derived.by(() => {
		const byCat = new Map<string, number>();
		for (const i of inventory) {
			const c = drugById.get(i.drug_id)?.category ?? 'Other';
			byCat.set(c, (byCat.get(c) ?? 0) + i.units_28d);
		}
		return [...byCat.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10);
	});
	const categoryChart = $derived(
		barChart(
			topCategories.map(([c]) => c),
			topCategories.map(([, u]) => u),
			'Units (28 days)'
		)
	);

	// Items that need attention first: out of stock, then lowest days of cover.
	const alerts = $derived(
		withStatus
			.filter((i) => i.status !== 'ok')
			.sort((a, b) => (a.status === b.status ? (a.cover ?? 1e9) - (b.cover ?? 1e9) : a.status === 'out' ? -1 : 1))
			.slice(0, 8)
	);

	// All-stores view: rank stores by last-4-week units.
	const storeRanking = $derived.by(() => {
		if (session.storeId !== null) return [];
		const cutoff = last4[0]?.week ?? '';
		const byStore = new Map<number, number>();
		for (const r of data.storeWeeks) if (r.week >= cutoff) byStore.set(r.store_id, (byStore.get(r.store_id) ?? 0) + r.units);
		return [...byStore.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10);
	});
	const storeChart = $derived(
		barChart(
			storeRanking.map(([id]) => storeById.get(id)?.name.replace('MediCast ', '') ?? ''),
			storeRanking.map(([, u]) => u),
			'Units (4 weeks)'
		)
	);
</script>

<svelte:head><title>Dashboard · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Dashboard</h1>
		<p>{store ? `${store.name} · ${store.city}, ${store.state}` : 'All MediCast stores'} · last 4 weeks unless noted</p>
	</div>
</div>

<div class="stack">
	<div class="grid kpis">
		<StatCard label="Units sold" value={fmtInt(units4)} change={fmtChange(units4, sum(prev4.map((w) => w.units)))} hint="vs previous 4 weeks" />
		<StatCard label="Sales value" value={fmtINR(value4)} change={fmtChange(value4, sum(prev4.map((w) => w.value)))} hint="vs previous 4 weeks" />
		<StatCard label="Items low or out of stock" value={fmtInt(lowCount + outCount)} hint={`${fmtInt(outCount)} out of stock · ${fmtInt(inventory.length)} items stocked`} />
		<StatCard label="Stock-out days" value={fmtInt(stockoutDays)} hint="item-days with no stock, last 28 days" />
		<StatCard label="Customers" value={fmtInt(customers)} hint="registered" />
	</div>

	<div class="card">
		<div class="card-header">
			<div>
				<h2>Weekly units sold</h2>
				<p>{store ? store.name : 'All stores'}</p>
			</div>
			<div class="segmented" role="group" aria-label="Time range">
				{#each RANGES as r (r.label)}
					<button aria-pressed={range === r.weeks} onclick={() => (range = r.weeks)}>{r.label}</button>
				{/each}
			</div>
		</div>
		<Chart config={trend} height={280} label="Weekly units sold" />
	</div>

	<div class="grid two">
		<div class="card">
			<div class="card-header"><div><h2>Top 10 drugs</h2><p>Units sold, last 28 days</p></div></div>
			<Chart config={topDrugsChart} height={320} label="Top 10 drugs by units sold" />
		</div>
		<div class="card">
			<div class="card-header"><div><h2>Top categories</h2><p>Units sold, last 28 days</p></div></div>
			<Chart config={categoryChart} height={320} label="Top categories by units sold" />
		</div>
	</div>

	<div class="grid two">
		<div class="card flush">
			<div class="card-header">
				<div><h2>Needs attention</h2><p>Out of stock or at/below reorder level</p></div>
				<a href="/inventory" class="small">View inventory →</a>
			</div>
			<div class="table-wrap">
				<table class="data">
					<thead>
						<tr>
							<th>Drug</th>
							{#if !store}<th>Store</th>{/if}
							<th class="num">In stock</th>
							<th class="num">Days of cover</th>
							<th>Status</th>
						</tr>
					</thead>
					<tbody>
						{#each alerts as a (a.id)}
							<tr>
								<td><a href="/drugs/{drugById.get(a.drug_id)?.code}">{drugById.get(a.drug_id)?.name}</a></td>
								{#if !store}<td class="small">{storeById.get(a.store_id)?.name}</td>{/if}
								<td class="num">{fmtInt(a.current_stock)}</td>
								<td class="num">{a.cover === null ? '—' : a.cover.toFixed(1)}</td>
								<td><StatusBadge status={a.status} /></td>
							</tr>
						{:else}
							<tr><td colspan="5" class="empty">Everything is in stock.</td></tr>
						{/each}
					</tbody>
				</table>
			</div>
		</div>

		{#if !store}
			<div class="card">
				<div class="card-header"><div><h2>Top 10 stores</h2><p>Units sold, last 4 weeks</p></div></div>
				<Chart config={storeChart} height={320} label="Top 10 stores by units sold" />
			</div>
		{:else}
			<div class="card">
				<div class="card-header"><div><h2>Store details</h2></div><a href="/stores/{store.code}" class="small">Open store →</a></div>
				<dl class="facts">
					<dt>Address</dt><dd>{store.address_line}, {store.city} {store.pincode}</dd>
					<dt>Region</dt><dd>{store.region}</dd>
					<dt>Phone</dt><dd>{store.phone}</dd>
					<dt>Supplier lead time</dt><dd>{store.lead_time_days} days</dd>
					<dt>Catchment population</dt><dd>{fmtInt(store.catchment_population)}</dd>
					<dt>Items stocked</dt><dd>{fmtInt(inventory.length)}</dd>
				</dl>
			</div>
		{/if}
	</div>
</div>

<style>
	.facts {
		display: grid;
		grid-template-columns: max-content 1fr;
		gap: 10px 20px;
		margin: 0;
	}
	dt {
		color: var(--ink-2);
	}
	dd {
		margin: 0;
	}
</style>
