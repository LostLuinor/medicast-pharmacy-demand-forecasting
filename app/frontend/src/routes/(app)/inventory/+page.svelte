<script lang="ts">
	import Modal from '#lib/components/Modal.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import Pagination from '#lib/components/Pagination.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { setStockCount } from '#lib/api.ts';
	import { STATUS_LABEL, daysOfCover, fmtInt, stockStatus } from '#lib/format.ts';
	import { inScope, stockedBy } from '#lib/scope.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { InventoryItem, StockStatus } from '#lib/types.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const PAGE_SIZE = 50;
	let search = $state('');
	let category = $state('');
	let status = $state<StockStatus | ''>('');
	let page = $state(1);

	// Stock counts entered in this session (mock writes; kept in localStorage by the API layer).
	let counted = $state<Record<number, number>>({});

	const drugById = $derived(new Map(data.drugs.map((d) => [d.id, d])));
	const storeById = $derived(new Map(data.stores.map((s) => [s.id, s])));
	const categories = $derived([...new Set(data.drugs.map((d) => d.category))].sort());
	const showStore = $derived(session.storeId === null);

	const rows = $derived(
		stockedBy(inScope(data.inventory, session.storeId), data.meta.data_as_of).map((i) => {
			const item = i.id in counted ? { ...i, current_stock: counted[i.id] } : i;
			return { ...item, drug: drugById.get(i.drug_id)!, status: stockStatus(item), cover: daysOfCover(item) };
		})
	);

	const counts = $derived({
		out: rows.filter((r) => r.status === 'out').length,
		low: rows.filter((r) => r.status === 'low').length,
		ok: rows.filter((r) => r.status === 'ok').length
	});

	const filtered = $derived.by(() => {
		const q = search.trim().toLowerCase();
		return rows
			.filter(
				(r) =>
					(!q || r.drug.name.toLowerCase().includes(q) || r.drug.code.toLowerCase().includes(q)) &&
					(!category || r.drug.category === category) &&
					(!status || r.status === status)
			)
			.sort((a, b) => order(a.status) - order(b.status) || (a.cover ?? 1e9) - (b.cover ?? 1e9));
	});
	const pageRows = $derived(filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE));

	function order(s: StockStatus) {
		return s === 'out' ? 0 : s === 'low' ? 1 : 2;
	}

	// Reset to page 1 when filters change.
	$effect(() => {
		void [search, category, status, session.storeId];
		page = 1;
	});

	// ---- update stock count ----
	let editing = $state<(InventoryItem & { drugName: string }) | null>(null);
	let newCount = $state(0);
	let modalOpen = $state(false);

	function openCount(r: (typeof rows)[number]) {
		editing = { ...r, drugName: r.drug.name };
		newCount = r.current_stock;
		modalOpen = true;
	}

	async function saveCount(e: SubmitEvent) {
		e.preventDefault();
		if (!editing || newCount < 0) return;
		await setStockCount(editing.id, newCount);
		counted[editing.id] = newCount;
		modalOpen = false;
	}

	const canEdit = $derived(session.user?.role !== 'assistant');
</script>

<svelte:head><title>Inventory · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Inventory</h1>
		<p>Current stock against reorder levels. Reorder level = average daily sales × supplier lead time.</p>
	</div>
</div>

<div class="chips" role="group" aria-label="Filter by status">
	<button class="chip" aria-pressed={status === ''} onclick={() => (status = '')}>All <b>{fmtInt(rows.length)}</b></button>
	{#each ['out', 'low', 'ok'] as const as s (s)}
		<button class="chip {s}" aria-pressed={status === s} onclick={() => (status = status === s ? '' : s)}>
			{STATUS_LABEL[s]} <b>{fmtInt(counts[s])}</b>
		</button>
	{/each}
</div>

<div class="card flush">
	<div class="toolbar" style="padding: 16px 16px 0">
		<SearchInput bind:value={search} placeholder="Search drug name or code" />
		<select class="select" bind:value={category} aria-label="Category">
			<option value="">All categories</option>
			{#each categories as c (c)}<option value={c}>{c}</option>{/each}
		</select>
	</div>

	<div class="table-wrap">
		<table class="data">
			<thead>
				<tr>
					<th>Drug</th>
					<th>Category</th>
					{#if showStore}<th>Store</th>{/if}
					<th class="num">In stock</th>
					<th class="num">Reorder level</th>
					<th class="num">Sold (28 d)</th>
					<th class="num">Days of cover</th>
					<th class="num">Stock-out days</th>
					<th>Status</th>
					{#if canEdit}<th></th>{/if}
				</tr>
			</thead>
			<tbody>
				{#each pageRows as r (r.id)}
					<tr>
						<td>
							<a href="/drugs/{r.drug.code}">{r.drug.name}</a>
							<div class="small muted">{r.drug.code}</div>
						</td>
						<td class="small">{r.drug.category}</td>
						{#if showStore}<td class="small"><a href="/stores/{storeById.get(r.store_id)?.code}">{storeById.get(r.store_id)?.name}</a></td>{/if}
						<td class="num"><strong>{fmtInt(r.current_stock)}</strong>{#if r.id in counted}<div class="small muted">counted</div>{/if}</td>
						<td class="num">{fmtInt(r.reorder_level)}</td>
						<td class="num">{fmtInt(r.units_28d)}</td>
						<td class="num">{r.cover === null ? '—' : r.cover.toFixed(1)}</td>
						<td class="num">{r.stockout_days_28d || '—'}</td>
						<td><StatusBadge status={r.status} /></td>
						{#if canEdit}<td><button class="btn small" onclick={() => openCount(r)}>Update count</button></td>{/if}
					</tr>
				{:else}
					<tr><td colspan="10" class="empty">No items match these filters.</td></tr>
				{/each}
			</tbody>
		</table>
	</div>
	<Pagination bind:page total={filtered.length} size={PAGE_SIZE} />
</div>

<Modal bind:open={modalOpen} title="Update stock count" width={420}>
	{#if editing}
		<form class="stack" onsubmit={saveCount}>
			<div>
				<strong>{editing.drugName}</strong>
				<div class="small muted">{storeById.get(editing.store_id)?.name} · currently {fmtInt(editing.current_stock)} units</div>
			</div>
			<div class="field">
				<label for="count">Counted quantity on shelf</label>
				<input id="count" class="input" type="number" min="0" step="1" bind:value={newCount} required />
			</div>
			<div class="actions">
				<button type="button" class="btn" onclick={() => (modalOpen = false)}>Cancel</button>
				<button class="btn primary">Save count</button>
			</div>
		</form>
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
	.actions {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
	}
</style>
