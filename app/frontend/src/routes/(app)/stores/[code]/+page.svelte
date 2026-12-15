<script lang="ts">
	import Chart from '#lib/components/Chart.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import StatCard from '#lib/components/StatCard.svelte';
	import { barChart, lineChart } from '#lib/charts.ts';
	import {
		ROLE_LABEL,
		STORE_TYPE_LABEL,
		fmtChange,
		fmtDate,
		fmtINR,
		fmtInt,
		stockStatus
	} from '#lib/format.ts';
	import { RANGES, stockedBy, sum } from '#lib/scope.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	let range = $state<number>(52);
	let measure = $state<'units' | 'value'>('units');

	const s = $derived(data.store);
	const drugById = $derived(new Map(data.drugs.map((d) => [d.id, d])));
	const weeks = $derived(data.weeks);
	const last4 = $derived(weeks.slice(-4));
	const prev4 = $derived(weeks.slice(-8, -4));
	const stocked = $derived(stockedBy(data.inventory, data.meta.data_as_of));
	const lowOrOut = $derived(stocked.filter((i) => stockStatus(i) !== 'ok').length);

	const shown = $derived(range === Infinity ? weeks : weeks.slice(-range));
	const trend = $derived(
		measure === 'units'
			? lineChart(shown.map((w) => w.week), shown.map((w) => w.units), 'Units sold')
			: lineChart(shown.map((w) => w.week), shown.map((w) => w.value), 'Sales value', fmtINR)
	);

	// Monthly history table (weeks grouped by the month they start in), newest first.
	const months = $derived.by(() => {
		const m = new Map<string, { units: number; value: number; closed: number }>();
		for (const w of weeks) {
			const key = w.week.slice(0, 7);
			const t = m.get(key) ?? { units: 0, value: 0, closed: 0 };
			t.units += w.units;
			t.value += w.value;
			t.closed += w.closed_days;
			m.set(key, t);
		}
		return [...m.entries()].sort(([a], [b]) => b.localeCompare(a));
	});
	const monthFmt = new Intl.DateTimeFormat('en-IN', { month: 'long', year: 'numeric' });

	const topDrugs = $derived([...stocked].sort((a, b) => b.units_28d - a.units_28d).slice(0, 8));
	const topChart = $derived(
		barChart(
			topDrugs.map((i) => drugById.get(i.drug_id)?.name ?? ''),
			topDrugs.map((i) => i.units_28d),
			'Units (28 days)'
		)
	);

	const staff = $derived(
		[...data.staff].sort((a, b) => ['store_manager', 'pharmacist', 'assistant', 'admin'].indexOf(a.role) - ['store_manager', 'pharmacist', 'assistant', 'admin'].indexOf(b.role))
	);
	const mapUrl = $derived(`https://www.openstreetmap.org/?mlat=${s.latitude}&mlon=${s.longitude}#map=15/${s.latitude}/${s.longitude}`);
</script>

<svelte:head><title>{s.name} · MediCast</title></svelte:head>

<a class="back small" href="/stores"><Icon name="arrow_left" size={14} /> All stores</a>

<div class="page-header">
	<div>
		<h1>{s.name}</h1>
		<p>{s.code} · {STORE_TYPE_LABEL[s.store_type]} · {s.region} region{s.id === session.user?.store_id ? ' · your store' : ''}</p>
	</div>
</div>

<div class="stack">
	<div class="grid kpis">
		<StatCard label="Units sold (4 weeks)" value={fmtInt(sum(last4.map((w) => w.units)))} change={fmtChange(sum(last4.map((w) => w.units)), sum(prev4.map((w) => w.units)))} hint="vs previous 4 weeks" />
		<StatCard label="Sales value (4 weeks)" value={fmtINR(sum(last4.map((w) => w.value)))} change={fmtChange(sum(last4.map((w) => w.value)), sum(prev4.map((w) => w.value)))} />
		<StatCard label="Items low or out" value={fmtInt(lowOrOut)} hint={`of ${fmtInt(stocked.length)} stocked`} />
		<StatCard label="Customers" value={fmtInt(data.customerCount)} />
		<StatCard label="Staff" value={fmtInt(data.staff.length)} />
	</div>

	<div class="grid main-side">
		<div class="card">
			<div class="card-header">
				<div><h2>Sales history</h2><p>Weekly, {fmtDate(data.meta.data_from)} – {fmtDate(data.meta.data_as_of)}</p></div>
				<div class="controls">
					<div class="segmented" role="group" aria-label="Measure">
						<button aria-pressed={measure === 'units'} onclick={() => (measure = 'units')}>Units</button>
						<button aria-pressed={measure === 'value'} onclick={() => (measure = 'value')}>Value</button>
					</div>
					<div class="segmented" role="group" aria-label="Time range">
						{#each RANGES as r (r.label)}
							<button aria-pressed={range === r.weeks} onclick={() => (range = r.weeks)}>{r.label}</button>
						{/each}
					</div>
				</div>
			</div>
			<Chart config={trend} height={300} label="Weekly sales history for {s.name}" />
		</div>

		<div class="card">
			<div class="card-header"><h2>Store details</h2></div>
			<dl class="facts">
				<dt>Address</dt><dd>{s.address_line}<br />{s.city}, {s.state} {s.pincode}</dd>
				<dt>Phone</dt><dd>{s.phone}</dd>
				<dt>Location</dt><dd><a href={mapUrl} target="_blank" rel="noopener noreferrer">{s.latitude.toFixed(4)}, {s.longitude.toFixed(4)} ↗</a></dd>
				<dt>Store type</dt><dd>{STORE_TYPE_LABEL[s.store_type]}</dd>
				<dt>Supplier lead time</dt><dd>{s.lead_time_days} days</dd>
				<dt>Catchment</dt><dd>{fmtInt(s.catchment_population)} people</dd>
				<dt>Items stocked</dt><dd>{fmtInt(stocked.length)}</dd>
			</dl>
		</div>
	</div>

	<div class="grid two">
		<div class="card">
			<div class="card-header"><div><h2>Best sellers</h2><p>Units sold, last 28 days</p></div></div>
			<Chart config={topChart} height={300} label="Best-selling drugs at {s.name}" />
		</div>
		<div class="card flush">
			<div class="card-header"><div><h2>Staff</h2><p>{data.staff.length} people</p></div></div>
			<div class="table-wrap">
				<table class="data">
					<thead><tr><th>Name</th><th>Role</th><th>Phone</th><th>Since</th></tr></thead>
					<tbody>
						{#each staff as e (e.id)}
							<tr>
								<td><strong>{e.full_name}</strong><div class="small muted">{e.code}</div></td>
								<td>{ROLE_LABEL[e.role]}</td>
								<td class="small">{e.phone}</td>
								<td class="small">{fmtDate(e.hired_on)}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		</div>
	</div>

	<div class="card flush">
		<div class="card-header"><div><h2>Monthly history</h2><p>Grouped by the month each week starts in</p></div></div>
		<div class="table-wrap history">
			<table class="data">
				<thead><tr><th>Month</th><th class="num">Units sold</th><th class="num">Sales value</th><th class="num">Closed days</th></tr></thead>
				<tbody>
					{#each months as [m, t] (m)}
						<tr>
							<td>{monthFmt.format(new Date(`${m}-01`))}</td>
							<td class="num">{fmtInt(t.units)}</td>
							<td class="num">{fmtINR(t.value)}</td>
							<td class="num">{t.closed || '—'}</td>
						</tr>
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
	.controls {
		display: flex;
		gap: 8px;
		flex-wrap: wrap;
	}
	.facts {
		display: grid;
		grid-template-columns: max-content 1fr;
		gap: 10px 18px;
		margin: 0;
	}
	dt {
		color: var(--ink-2);
	}
	dd {
		margin: 0;
	}
	.history {
		max-height: 420px;
		overflow-y: auto;
	}
</style>
