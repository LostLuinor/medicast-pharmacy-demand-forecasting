<script lang="ts">
	import { page as current } from '$app/state';
	import { api, apiUrl } from '#lib/api.ts';
	import DataState from '#lib/components/DataState.svelte';
	import FilterBar from '#lib/components/FilterBar.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import SortHeader from '#lib/components/SortHeader.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import { STATUS_LABEL, fmtDate, fmtDateTime, fmtInt } from '#lib/format.ts';
	import { useQuery } from '#lib/query.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { toasts } from '#lib/toasts.svelte.ts';
	import type { Adjustment, InventoryItem, InventoryPage, StockStatus } from '#lib/types.ts';

	const PAGE_SIZE = 25;
	type Sort = 'status' | 'drug' | 'store' | 'stock' | 'reorder' | 'sold' | 'cover' | 'stockouts';

	const initial = current.url.searchParams.get('status');
	let status = $state<StockStatus | ''>(initial === 'out' || initial === 'low' || initial === 'ok' ? initial : '');
	let search = $state('');
	let sort = $state<Sort>('status');
	let order = $state<'asc' | 'desc'>('asc');

	const scope = $derived({ store_id: filters.storeIds, category: filters.categories, search, ...filters.dates });
	const view = $derived(JSON.stringify([scope, status, sort, order]));
	// Back to the first page whenever the filters or sorting change.
	let page = $derived((void view, 1));

	const query = useQuery<InventoryPage>(() =>
		apiUrl('/inventory', { ...scope, status, sort, order, page, page_size: PAGE_SIZE })
	);
	const data = $derived(query.data);
	const showStore = $derived(filters.storeIds.length !== 1 && session.stores.length > 1);
	const canCount = $derived(session.can('stock:write'));
	const all = $derived(data ? data.counts.out + data.counts.low + data.counts.ok : 0);

	function sortBy(key: Sort) {
		if (sort === key) order = order === 'asc' ? 'desc' : 'asc';
		else {
			sort = key;
			order = key === 'sold' || key === 'stockouts' ? 'desc' : 'asc';
		}
	}

	// ---- stock count ----
	let editing = $state<InventoryItem | null>(null);
	let countOpen = $state(false);
	let count = $state<number | null>(0);
	let note = $state('');
	let saving = $state(false);
	let formError = $state('');

	function openCount(item: InventoryItem) {
		editing = item;
		count = item.current_stock;
		note = formError = '';
		countOpen = true;
	}

	async function saveCount(e: SubmitEvent) {
		e.preventDefault();
		if (!editing || count === null) return;
		saving = true;
		try {
			await api.patch(`/inventory/${editing.id}`, { count, note: note || null });
			toasts.show(`${editing.drug_name} at ${editing.store_name} set to ${fmtInt(count)}.`);
			countOpen = false;
			query.reload();
		} catch (err) {
			formError = (err as Error).message;
		} finally {
			saving = false;
		}
	}

	// ---- history of counts: one item, or everything in the selected stores ----
	let historyOpen = $state(false);
	let historyTitle = $state('');
	let history = $state<Adjustment[] | null>(null);

	async function showHistory(item: InventoryItem | null) {
		historyTitle = item ? `${item.drug_name} · ${item.store_name}` : 'Recent stock counts';
		history = null;
		historyOpen = true;
		try {
			const result = await api.get<{ items: Adjustment[] }>('/inventory/adjustments', {
				store_id: item ? item.store_id : filters.storeIds,
				inventory_id: item?.id,
				page_size: 50
			});
			history = result.items;
		} catch (err) {
			historyOpen = false;
			toasts.show((err as Error).message, 'bad');
		}
	}
</script>

<svelte:head><title>Inventory · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Inventory</h1>
		<p>Current stock against reorder levels. Sold and stock-out days cover {fmtDate(filters.dates.from)} – {fmtDate(filters.dates.to)}.</p>
	</div>
	<div class="header-actions">
		<button class="btn" onclick={() => showHistory(null)}><Icon name="history" size={16} /> Count history</button>
		<a class="btn" href={apiUrl('/inventory/export.csv', { ...scope, status })} download>
			<Icon name="download" size={16} /> Export CSV
		</a>
	</div>
</div>

<FilterBar stores dates categories>
	<SearchInput bind:value={search} placeholder="Search drug name or code" />
</FilterBar>

<DataState {query}>
	{#if data}
		<div class="chips" role="group" aria-label="Filter by status">
			<button class="chip" aria-pressed={status === ''} onclick={() => (status = '')}>All <b>{fmtInt(all)}</b></button>
			{#each ['out', 'low', 'ok'] as const as s (s)}
				<button class="chip {s}" aria-pressed={status === s} onclick={() => (status = status === s ? '' : s)}>
					{STATUS_LABEL[s]} <b>{fmtInt(data.counts[s])}</b>
				</button>
			{/each}
		</div>

		<div class="card flush">
			<div class="table-wrap">
				<table class="data">
					<thead>
						<tr>
							<SortHeader key="drug" label="Drug" {sort} {order} onsort={sortBy} />
							{#if showStore}<SortHeader key="store" label="Store" {sort} {order} onsort={sortBy} />{/if}
							<SortHeader key="stock" label="In stock" num {sort} {order} onsort={sortBy} />
							<SortHeader key="reorder" label="Reorder at" num {sort} {order} onsort={sortBy} />
							<SortHeader key="sold" label="Sold" num {sort} {order} onsort={sortBy} />
							<SortHeader key="cover" label="Days of cover" num {sort} {order} onsort={sortBy} />
							<SortHeader key="stockouts" label="Stock-out days" num {sort} {order} onsort={sortBy} />
							<SortHeader key="status" label="Status" {sort} {order} onsort={sortBy} />
							<th><span class="sr-only">Actions</span></th>
						</tr>
					</thead>
					<tbody>
						{#each data.items as r (r.id)}
							<tr>
								<td>
									<a href="/drugs/{r.drug_code}">{r.drug_name}</a>
									<div class="small muted">{r.drug_code} · {r.category}</div>
								</td>
								{#if showStore}<td class="small"><a href="/stores/{r.store_code}">{r.store_name}</a></td>{/if}
								<td class="num"><strong>{fmtInt(r.current_stock)}</strong></td>
								<td class="num">{fmtInt(r.reorder_level)}</td>
								<td class="num">{fmtInt(r.units_period)}</td>
								<td class="num">{r.days_of_cover ?? '—'}</td>
								<td class="num">{r.stockout_days || '—'}</td>
								<td><StatusBadge status={r.status} /></td>
								<td class="nowrap">
									{#if canCount}<button class="btn small" onclick={() => openCount(r)}>Count</button>{/if}
									<button class="btn small" aria-label="Count history for {r.drug_name}" onclick={() => showHistory(r)}>
										<Icon name="history" size={14} />
									</button>
								</td>
							</tr>
						{:else}
							<tr><td colspan="9" class="empty">No items match these filters.</td></tr>
						{/each}
					</tbody>
				</table>
			</div>
			<Pagination bind:page total={data.total} size={PAGE_SIZE} />
		</div>
	{/if}
</DataState>

<Modal bind:open={countOpen} title="Record a stock count" width={420}>
	{#if editing}
		<form class="stack" onsubmit={saveCount}>
			<div>
				<strong>{editing.drug_name}</strong>
				<div class="small muted">{editing.store_name} · system says {fmtInt(editing.current_stock)} units</div>
			</div>
			<div class="field">
				<label for="count">Counted quantity on shelf</label>
				<input id="count" class="input" type="number" min="0" max="1000000" step="1" bind:value={count} required />
			</div>
			<div class="field">
				<label for="note">Note (optional)</label>
				<input id="note" class="input" maxlength="200" placeholder="e.g. damaged strips removed" bind:value={note} />
			</div>
			{#if formError}<p class="error" role="alert">{formError}</p>{/if}
			<div class="form-actions">
				<button type="button" class="btn" onclick={() => (countOpen = false)}>Cancel</button>
				<button class="btn primary" disabled={saving}>{saving ? 'Saving…' : 'Save count'}</button>
			</div>
		</form>
	{/if}
</Modal>

<Modal bind:open={historyOpen} title={historyTitle} width={680}>
	{#if history === null}
		<div class="empty">Loading…</div>
	{:else if !history.length}
		<div class="empty">No stock counts recorded yet.</div>
	{:else}
		<div class="table-wrap">
			<table class="data">
				<thead><tr><th>When</th><th>Item</th><th class="num">Change</th><th>By</th><th>Note</th></tr></thead>
				<tbody>
					{#each history as h (h.id)}
						<tr>
							<td class="small">{fmtDateTime(h.created_at)}</td>
							<td class="small">{h.drug_name}<div class="muted">{h.store_name}</div></td>
							<td class="num">{fmtInt(h.old_count)} → <strong>{fmtInt(h.new_count)}</strong></td>
							<td class="small">{h.counted_by ?? '—'}</td>
							<td class="small">{h.note ?? '—'}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</Modal>

<style>
	.chips {
		display: flex;
		gap: 8px;
		flex-wrap: wrap;
		margin-bottom: 14px;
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
	.chip.out b {
		color: var(--critical-ink);
	}
	.chip.low b {
		color: var(--warning-ink);
	}
	.chip.ok b {
		color: var(--good-ink);
	}
</style>
