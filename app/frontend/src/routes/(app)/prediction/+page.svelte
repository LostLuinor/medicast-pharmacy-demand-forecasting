<script lang="ts">
	import { api, apiUrl } from '#lib/api.ts';
	import { forecastChart, FORECAST, SERIES_1 } from '#lib/charts.ts';
	import ChartCard from '#lib/components/ChartCard.svelte';
	import DataState from '#lib/components/DataState.svelte';
	import FilterBar from '#lib/components/FilterBar.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import SortHeader from '#lib/components/SortHeader.svelte';
	import StatCard from '#lib/components/StatCard.svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import { fmtDate, fmtInt, fmtShortDate } from '#lib/format.ts';
	import { useQuery } from '#lib/query.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { toasts } from '#lib/toasts.svelte.ts';

	type Model = {
		model: string;
		about: string | null;
		window_start: string;
		window_end: string;
		trained_through: string;
		scores: Record<string, number> | null;
		flagged_share: number | null;
	};
	type Item = {
		store_id: number;
		store_code: string;
		store_name: string;
		drug_id: number;
		drug_code: string;
		drug_name: string;
		category: string;
		forecast_units: number;
		expected: number;
		current_stock: number;
		days_of_cover: number | null;
		runs_out: boolean;
		dont_trust: boolean;
		reason: string | null;
	};
	type ItemsPage = {
		period: { start: string; end: string; days: number };
		total: number;
		totals: { expected: number; forecast_units: number; flagged: number; runs_out: number };
		items: Item[];
	};
	type Day = { date: string; forecast: number; low: number; high: number; expected: number; dont_trust: boolean; reason: string | null };
	type Daily = {
		store_name: string;
		drug_name: string;
		drug_code: string;
		current_stock: number;
		history: { date: string; units_sold: number }[];
		forecast: Day[];
	};
	type Chain = {
		stores: number;
		total_expected: number;
		history: { date: string; units_sold: number }[];
		forecast: { date: string; expected: number; forecast: number; flagged_items: number }[];
	};
	type Order = {
		store_id: number;
		store_name: string;
		drug_id: number;
		drug_code: string;
		drug_name: string;
		category: string;
		lead_time_days: number;
		cover_days: number;
		expected_need: number;
		safety_stock: number;
		stock_on_hand: number;
		order_quantity: number;
		check_before_ordering: boolean;
		reason: string | null;
	};
	type OrdersPage = { total: number; totals: { units_to_order: number; check_first: number }; items: Order[] };
	type Sort = 'expected' | 'forecast' | 'cover' | 'drug' | 'store' | 'flagged';

	const PAGE_SIZE = 25;
	let tab = $state<'items' | 'orders'>('items');
	let days = $state(28);
	let search = $state('');
	let show = $state<'' | 'flagged' | 'runs_out'>('');
	let sort = $state<Sort>('expected');
	let order = $state<'asc' | 'desc'>('desc');

	const model = useQuery<Model>(() => apiUrl('/forecasts/model'));
	const scope = $derived({ store_id: filters.storeIds, category: filters.categories, search });
	const view = $derived(JSON.stringify([scope, days, show, sort, order]));
	let page = $derived((void view, 1));
	let orderPage = $derived((void JSON.stringify(scope), 1));

	const items = useQuery<ItemsPage>(() =>
		apiUrl('/forecasts', {
			...scope,
			days,
			flagged: show === 'flagged' ? true : undefined,
			runs_out: show === 'runs_out' ? true : undefined,
			sort,
			order,
			page,
			page_size: PAGE_SIZE
		})
	);
	const chain = useQuery<Chain>(() => apiUrl('/forecasts/chain', { store_id: filters.storeIds, category: filters.categories }));
	const orders = useQuery<OrdersPage>(() => apiUrl('/forecasts/reorder', { ...scope, page: orderPage, page_size: PAGE_SIZE }));

	const showStore = $derived(filters.storeIds.length !== 1 && session.stores.length > 1);
	// JSONB does not keep key order: pick the backtest WAPE by name, and skip scores this model does not have.
	const wape = $derived(
		Object.entries(model.data?.scores ?? {}).find(([k, v]) => typeof v === 'number' && k.startsWith('WAPE') && k.includes('backtest')) ?? null
	);
	const chainConfig = $derived(chain.data ? forecastChart(chain.data.history, chain.data.forecast) : null);

	function sortBy(key: Sort) {
		if (sort === key) order = order === 'asc' ? 'desc' : 'asc';
		else {
			sort = key;
			order = key === 'drug' || key === 'store' || key === 'cover' ? 'asc' : 'desc';
		}
	}

	// ---- one item, day by day ----
	let open = $state(false);
	let detail = $state<Daily | null>(null);

	async function showItem(r: { store_id: number; drug_id: number }) {
		detail = null;
		open = true;
		try {
			detail = await api.get<Daily>('/forecasts/daily', { store_id: r.store_id, drug_id: r.drug_id });
		} catch (err) {
			open = false;
			toasts.show((err as Error).message, 'bad');
		}
	}
	const detailConfig = $derived(detail ? forecastChart(detail.history, detail.forecast) : null);
	const warnings = $derived(detail ? [...new Set(detail.forecast.filter((d) => d.reason).map((d) => d.reason))] : []);
</script>

<svelte:head><title>Prediction · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Prediction</h1>
		{#if model.data}
			<p>
				Demand for {fmtDate(model.data.window_start)} – {fmtDate(model.data.window_end)}, from sales up to
				{fmtDate(model.data.trained_through)}.
			</p>
		{:else}
			<p>Demand forecast for the next 28 days.</p>
		{/if}
	</div>
	{#if model.data}
		<div class="model" title={model.data.about ?? ''}>
			<Icon name="prediction" size={16} />
			<span><strong>{model.data.model}</strong>{#if wape} · {wape[0]} {wape[1].toFixed(3)}{/if}</span>
		</div>
	{/if}
</div>

{#if model.error}
	<div class="card intro">
		<div class="icon"><Icon name="prediction" size={26} /></div>
		<div>
			<h2>No forecast loaded yet</h2>
			<p class="muted">{model.error} An administrator loads one with <code>python -m scripts.load_forecast</code>.</p>
		</div>
	</div>
{:else}
	<FilterBar stores categories>
		<SearchInput bind:value={search} placeholder="Search drug name or code" />
	</FilterBar>

	<div class="stack">
		{#if items.data && orders.data}
			<div class="grid four">
				<StatCard label="Expected units, {days} days" value={fmtInt(items.data.totals.expected)}
					hint="Adds up across stores and the chain" />
				<StatCard label="Will run out" value={fmtInt(items.data.totals.runs_out)}
					hint="items whose stock won't cover {days} days" />
				<StatCard label="Don't trust" value={fmtInt(items.data.totals.flagged)}
					hint="items to check by hand before acting" />
				<StatCard label="Units to order now" value={fmtInt(orders.data.totals.units_to_order)}
					hint="{fmtInt(orders.data.total)} orders, {fmtInt(orders.data.totals.check_first)} to check first" />
			</div>
		{/if}

		{#if chainConfig && chain.data}
			<ChartCard
				title="Units per day across {chain.data.stores} store{chain.data.stores === 1 ? '' : 's'}"
				subtitle="Last 8 weeks of sales, then the forecast. Expected units are what totals and orders add up."
				config={chainConfig}
				legend={[
					{ label: 'Sold', color: SERIES_1 },
					{ label: 'Forecast (solid) · expected units (dashed)', color: FORECAST }
				]}
				columns={['Date', 'Sold', 'Forecast', 'Expected']}
				rows={[
					...chain.data.history.map((h) => [fmtShortDate(h.date), h.units_sold, '', '']),
					...chain.data.forecast.map((f) => [fmtShortDate(f.date), '', f.forecast, f.expected])
				]}
			/>
		{/if}

		<div class="tabs" role="tablist">
			<button role="tab" aria-selected={tab === 'items'} onclick={() => (tab = 'items')}>Forecast by item</button>
			<button role="tab" aria-selected={tab === 'orders'} onclick={() => (tab = 'orders')}>Suggested orders</button>
		</div>

		{#if tab === 'items'}
			<DataState query={items}>
				{#if items.data}
					<div class="toolbar">
						<div class="chips" role="group" aria-label="Show">
							<button class="chip" aria-pressed={show === ''} onclick={() => (show = '')}>All <b>{fmtInt(items.data.total)}</b></button>
							<button class="chip" aria-pressed={show === 'runs_out'} onclick={() => (show = show === 'runs_out' ? '' : 'runs_out')}>
								Will run out <b>{fmtInt(items.data.totals.runs_out)}</b>
							</button>
							<button class="chip" aria-pressed={show === 'flagged'} onclick={() => (show = show === 'flagged' ? '' : 'flagged')}>
								Don't trust <b>{fmtInt(items.data.totals.flagged)}</b>
							</button>
						</div>
						<label class="small">
							Next
							<select class="input" bind:value={days}>
								{#each [7, 14, 28] as d (d)}<option value={d}>{d} days</option>{/each}
							</select>
						</label>
					</div>
					<div class="card flush">
						<div class="table-wrap">
							<table class="data">
								<thead>
									<tr>
										<SortHeader key="drug" label="Drug" {sort} {order} onsort={sortBy} />
										{#if showStore}<SortHeader key="store" label="Store" {sort} {order} onsort={sortBy} />{/if}
										<SortHeader key="forecast" label="Forecast" num {sort} {order} onsort={sortBy} />
										<SortHeader key="expected" label="Expected" num {sort} {order} onsort={sortBy} />
										<th class="num">In stock</th>
										<SortHeader key="cover" label="Days of cover" num {sort} {order} onsort={sortBy} />
										<SortHeader key="flagged" label="Trust" {sort} {order} onsort={sortBy} />
									</tr>
								</thead>
								<tbody>
									{#each items.data.items as r (`${r.store_id}-${r.drug_id}`)}
										<tr class="clickable" onclick={() => showItem(r)}>
											<td>
												<button class="link" onclick={(e) => { e.stopPropagation(); showItem(r); }}>{r.drug_name}</button>
												<div class="small muted">{r.drug_code} · {r.category}</div>
											</td>
											{#if showStore}<td class="small">{r.store_name}</td>{/if}
											<td class="num">{fmtInt(r.forecast_units)}</td>
											<td class="num"><strong>{fmtInt(r.expected)}</strong></td>
											<td class="num" class:bad={r.runs_out}>{fmtInt(r.current_stock)}</td>
											<td class="num">{r.days_of_cover ?? '—'}</td>
											<td>
												{#if r.dont_trust}<span class="flag" title={r.reason ?? ''}>Check · {r.reason}</span>
												{:else}<span class="muted small">OK</span>{/if}
											</td>
										</tr>
									{:else}
										<tr><td colspan="7" class="empty">No items match these filters.</td></tr>
									{/each}
								</tbody>
							</table>
						</div>
						<Pagination bind:page total={items.data.total} size={PAGE_SIZE} />
					</div>
				{/if}
			</DataState>
		{:else}
			<DataState query={orders}>
				{#if orders.data}
					<div class="toolbar">
						<p class="small muted">
							Order = expected units until the next delivery after this one (lead time + 7 days) + safety stock − stock on hand.
							See the <a href="https://github.com/LostLuinor/medicast-pharmacy-demand-forecasting/blob/main/docs/reorder_guide.md" target="_blank" rel="noreferrer">reorder guide</a>.
						</p>
						<a class="btn" href={apiUrl('/forecasts/reorder/export.csv', scope)} download>
							<Icon name="download" size={16} /> Export CSV
						</a>
					</div>
					<div class="card flush">
						<div class="table-wrap">
							<table class="data">
								<thead>
									<tr>
										<th>Drug</th>
										{#if showStore}<th>Store</th>{/if}
										<th class="num">Covers</th>
										<th class="num">Expected need</th>
										<th class="num">Safety stock</th>
										<th class="num">On hand</th>
										<th class="num">Order</th>
										<th>Trust</th>
									</tr>
								</thead>
								<tbody>
									{#each orders.data.items as r (`${r.store_id}-${r.drug_id}`)}
										<tr class="clickable" onclick={() => showItem(r)}>
											<td>{r.drug_name}<div class="small muted">{r.drug_code} · {r.category}</div></td>
											{#if showStore}<td class="small">{r.store_name}</td>{/if}
											<td class="num small">{r.cover_days} days</td>
											<td class="num">{fmtInt(r.expected_need)}</td>
											<td class="num">{fmtInt(r.safety_stock)}</td>
											<td class="num">{fmtInt(r.stock_on_hand)}</td>
											<td class="num"><strong>{fmtInt(r.order_quantity)}</strong></td>
											<td>
												{#if r.check_before_ordering}<span class="flag" title={r.reason ?? ''}>Check first</span>
												{:else}<span class="muted small">OK</span>{/if}
											</td>
										</tr>
									{:else}
										<tr><td colspan="8" class="empty">Nothing needs ordering for these filters.</td></tr>
									{/each}
								</tbody>
							</table>
						</div>
						<Pagination bind:page={orderPage} total={orders.data.total} size={PAGE_SIZE} />
					</div>
				{/if}
			</DataState>
		{/if}
	</div>
{/if}

<Modal bind:open title={detail ? `${detail.drug_name} · ${detail.store_name}` : 'Loading…'} width={760}>
	{#if detail && detailConfig}
		<div class="stack">
			<p class="small muted">
				{fmtInt(detail.forecast.reduce((s, d) => s + d.expected, 0))} units expected over 28 days ·
				{fmtInt(detail.current_stock)} in stock. The shaded band is the 80% range: on 8 days in 10, sales should land inside it.
			</p>
			{#if warnings.length}
				<p class="flag-note"><Icon name="alert" size={14} /> Don't trust this forecast blindly: {warnings.join(', ')}.</p>
			{/if}
			<ChartCard
				title="Daily units"
				config={detailConfig}
				height={240}
				legend={[
					{ label: 'Sold', color: SERIES_1 },
					{ label: 'Forecast · expected (dashed) · 80% range', color: FORECAST }
				]}
				columns={['Date', 'Sold', 'Forecast', 'Low', 'High', 'Expected']}
				rows={[
					...detail.history.map((h) => [fmtShortDate(h.date), h.units_sold, '', '', '', '']),
					...detail.forecast.map((f) => [fmtShortDate(f.date), '', f.forecast, f.low, f.high, f.expected])
				]}
			/>
		</div>
	{:else}
		<div class="empty">Loading…</div>
	{/if}
</Modal>

<style>
	.model {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		padding: 6px 12px;
		border-radius: 999px;
		background: var(--brand-soft);
		color: var(--brand-strong);
		font-size: 13px;
	}
	.intro {
		display: flex;
		gap: 16px;
		align-items: center;
	}
	.icon {
		width: 52px;
		height: 52px;
		border-radius: 12px;
		display: grid;
		place-items: center;
		background: var(--brand-soft);
		color: var(--brand-strong);
		flex: none;
	}
	.grid.four {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
		gap: 14px;
	}
	.tabs {
		display: flex;
		gap: 4px;
		border-bottom: 1px solid var(--border-strong);
	}
	.tabs button {
		border: none;
		background: none;
		padding: 10px 14px;
		cursor: pointer;
		font: inherit;
		color: var(--muted, inherit);
		border-bottom: 2px solid transparent;
		margin-bottom: -1px;
	}
	.tabs button[aria-selected='true'] {
		color: var(--brand-strong);
		border-bottom-color: var(--brand);
		font-weight: 600;
	}
	.toolbar {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 12px;
		flex-wrap: wrap;
		margin-bottom: 14px;
	}
	.toolbar p {
		margin: 0;
		max-width: 70ch;
	}
	.toolbar label {
		display: inline-flex;
		gap: 8px;
		align-items: center;
	}
	.chips {
		display: flex;
		gap: 8px;
		flex-wrap: wrap;
	}
	.chip {
		border: 1px solid var(--border-strong);
		background: var(--surface);
		border-radius: 999px;
		padding: 6px 12px;
		cursor: pointer;
		display: inline-flex;
		gap: 6px;
	}
	.chip[aria-pressed='true'] {
		border-color: var(--brand);
		background: var(--brand-soft);
		color: var(--brand-strong);
	}
	.clickable {
		cursor: pointer;
	}
	.link {
		border: none;
		background: none;
		padding: 0;
		font: inherit;
		color: var(--brand-strong);
		cursor: pointer;
		text-align: left;
	}
	.flag {
		display: inline-block;
		padding: 2px 8px;
		border-radius: 999px;
		background: var(--warning-soft);
		color: var(--warning-ink);
		font-size: 12px;
		font-weight: 600;
		white-space: nowrap;
	}
	.flag-note {
		display: flex;
		gap: 6px;
		align-items: center;
		margin: 0;
		color: var(--warning-ink);
	}
	td.bad {
		color: var(--critical-ink);
		font-weight: 600;
	}
</style>
