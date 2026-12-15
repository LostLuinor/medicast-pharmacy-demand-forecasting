<script lang="ts">
	import Chart from '#lib/components/Chart.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import StatCard from '#lib/components/StatCard.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { lineChart } from '#lib/charts.ts';
	import { STORE_TYPE_LABEL, daysOfCover, fmtChange, fmtDate, fmtInt, fmtPrice, stockStatus } from '#lib/format.ts';
	import { RANGES, stockedBy, sum } from '#lib/scope.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	let range = $state<number>(52);
	const d = $derived(data.drug);
	const storeById = $derived(new Map(data.stores.map((s) => [s.id, s])));

	const weeks = $derived(data.weeks);
	const shown = $derived(range === Infinity ? weeks : weeks.slice(-range));
	const chart = $derived(lineChart(shown.map((w) => w.week), shown.map((w) => w.units), 'Units sold'));
	const last4 = $derived(sum(weeks.slice(-4).map((w) => w.units)));
	const prev4 = $derived(sum(weeks.slice(-8, -4).map((w) => w.units)));

	const stocked = $derived(stockedBy(data.inventory, data.meta.data_as_of));
	const rows = $derived(
		stocked
			.map((i) => ({ ...i, store: storeById.get(i.store_id)!, status: stockStatus(i), cover: daysOfCover(i) }))
			.sort((a, b) => (a.store_id === session.storeId ? -1 : b.store_id === session.storeId ? 1 : b.units_28d - a.units_28d))
	);
	const upcoming = $derived(data.inventory.length - stocked.length);
</script>

<svelte:head><title>{d.name} · MediCast</title></svelte:head>

<a class="back small" href="/drugs"><Icon name="arrow_left" size={14} /> All drugs</a>

<div class="page-header">
	<div>
		<h1>{d.name}</h1>
		<p>{d.code} · {d.category}</p>
	</div>
</div>

<div class="stack">
	<div class="grid kpis">
		<StatCard label="Units sold (4 weeks)" value={fmtInt(last4)} change={fmtChange(last4, prev4)} hint="all stores" />
		<StatCard label="List price" value={fmtPrice(d.list_price_inr)} hint="per unit" />
		<StatCard label="Shelf life" value={`${d.shelf_life_weeks} weeks`} />
		<StatCard label="Stocked at" value={`${stocked.length} stores`} hint={upcoming ? `+${upcoming} starting soon` : ''} />
		<StatCard label="Listed since" value={fmtDate(d.launch_date)} />
	</div>

	<div class="card">
		<div class="card-header">
			<div><h2>Weekly units sold</h2><p>All MediCast stores</p></div>
			<div class="segmented" role="group" aria-label="Time range">
				{#each RANGES as r (r.label)}
					<button aria-pressed={range === r.weeks} onclick={() => (range = r.weeks)}>{r.label}</button>
				{/each}
			</div>
		</div>
		{#if weeks.length}
			<Chart config={chart} height={280} label="Weekly units sold for {d.name}" />
		{:else}
			<div class="empty">No sales yet: this drug launches after the current data.</div>
		{/if}
	</div>

	<div class="card flush">
		<div class="card-header"><div><h2>Stock by store</h2><p>Your store is listed first</p></div></div>
		<div class="table-wrap">
			<table class="data">
				<thead>
					<tr>
						<th>Store</th>
						<th>Type</th>
						<th class="num">In stock</th>
						<th class="num">Reorder level</th>
						<th class="num">Sold (28 d)</th>
						<th class="num">Days of cover</th>
						<th>Status</th>
					</tr>
				</thead>
				<tbody>
					{#each rows as r (r.id)}
						<tr class:mine={r.store_id === session.storeId}>
							<td><a href="/stores/{r.store.code}">{r.store.name}</a><div class="small muted">{r.store.city}</div></td>
							<td class="small">{STORE_TYPE_LABEL[r.store.store_type]}</td>
							<td class="num">{fmtInt(r.current_stock)}</td>
							<td class="num">{fmtInt(r.reorder_level)}</td>
							<td class="num">{fmtInt(r.units_28d)}</td>
							<td class="num">{r.cover === null ? '—' : r.cover.toFixed(1)}</td>
							<td><StatusBadge status={r.status} /></td>
						</tr>
					{:else}
						<tr><td colspan="7" class="empty">Not stocked at any store yet.</td></tr>
					{/each}
				</tbody>
			</table>
		</div>
	</div>
</div>

<style>
	.back {
		display: inline-flex;
		align-items: center;
		gap: 4px;
		margin-bottom: 10px;
	}
	tr.mine td {
		background: var(--brand-soft);
	}
</style>
