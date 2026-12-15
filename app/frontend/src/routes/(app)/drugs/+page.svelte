<script lang="ts">
	import Pagination from '#lib/components/Pagination.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { fmtDate, fmtInt, fmtPrice, stockStatus } from '#lib/format.ts';
	import { inScope, stockedBy } from '#lib/scope.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { InventoryItem } from '#lib/types.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const PAGE_SIZE = 30;
	let search = $state('');
	let category = $state('');
	let sort = $state<'units' | 'name' | 'price'>('units');
	let page = $state(1);

	const categories = $derived([...new Set(data.drugs.map((d) => d.category))].sort());
	const single = $derived(session.storeId !== null);

	// Per-drug totals for the selected scope.
	const byDrug = $derived.by(() => {
		const m = new Map<number, { stores: number; units: number; stock: number; item?: InventoryItem }>();
		for (const i of stockedBy(inScope(data.inventory, session.storeId), data.meta.data_as_of)) {
			const t = m.get(i.drug_id) ?? { stores: 0, units: 0, stock: 0 };
			t.stores += 1;
			t.units += i.units_28d;
			t.stock += i.current_stock;
			t.item = i;
			m.set(i.drug_id, t);
		}
		return m;
	});

	const rows = $derived.by(() => {
		const q = search.trim().toLowerCase();
		const list = data.drugs
			.filter(
				(d) =>
					(!category || d.category === category) &&
					(!q || d.name.toLowerCase().includes(q) || d.code.toLowerCase().includes(q))
			)
			.map((d) => ({ ...d, t: byDrug.get(d.id) }));
		const cmp = {
			units: (a: (typeof list)[number], b: (typeof list)[number]) => (b.t?.units ?? -1) - (a.t?.units ?? -1),
			name: (a: (typeof list)[number], b: (typeof list)[number]) => a.name.localeCompare(b.name),
			price: (a: (typeof list)[number], b: (typeof list)[number]) => b.list_price_inr - a.list_price_inr
		}[sort];
		return list.sort(cmp);
	});
	const pageRows = $derived(rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE));

	$effect(() => {
		void [search, category, sort, session.storeId];
		page = 1;
	});
</script>

<svelte:head><title>Drugs · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Drugs</h1>
		<p>{fmtInt(data.drugs.length)} drugs in the MediCast catalogue across {categories.length} categories</p>
	</div>
</div>

<div class="card flush">
	<div class="toolbar" style="padding: 16px 16px 0">
		<SearchInput bind:value={search} placeholder="Search drug name or code" />
		<select class="select" bind:value={category} aria-label="Category">
			<option value="">All categories</option>
			{#each categories as c (c)}<option value={c}>{c}</option>{/each}
		</select>
		<select class="select" bind:value={sort} aria-label="Sort by">
			<option value="units">Sort: most sold</option>
			<option value="name">Sort: name A–Z</option>
			<option value="price">Sort: highest price</option>
		</select>
	</div>
	<div class="table-wrap">
		<table class="data">
			<thead>
				<tr>
					<th>Drug</th>
					<th>Category</th>
					<th class="num">List price</th>
					<th class="num">Shelf life</th>
					<th>Listed since</th>
					{#if single}
						<th class="num">In stock</th>
						<th>Status</th>
					{:else}
						<th class="num">Stores stocking</th>
						<th class="num">Total stock</th>
					{/if}
					<th class="num">Sold (28 d)</th>
				</tr>
			</thead>
			<tbody>
				{#each pageRows as d (d.id)}
					<tr>
						<td><a href="/drugs/{d.code}"><strong>{d.name}</strong></a><div class="small muted">{d.code}</div></td>
						<td class="small">{d.category}</td>
						<td class="num">{fmtPrice(d.list_price_inr)}</td>
						<td class="num">{d.shelf_life_weeks} wk</td>
						<td class="small" style="white-space: nowrap">{fmtDate(d.launch_date)}</td>
						{#if single}
							<td class="num">{d.t ? fmtInt(d.t.stock) : '—'}</td>
							<td>{#if d.t?.item}<StatusBadge status={stockStatus(d.t.item)} />{:else}<span class="muted small">Not stocked</span>{/if}</td>
						{:else}
							<td class="num">{d.t?.stores ?? 0}</td>
							<td class="num">{d.t ? fmtInt(d.t.stock) : '—'}</td>
						{/if}
						<td class="num">{d.t ? fmtInt(d.t.units) : '—'}</td>
					</tr>
				{:else}
					<tr><td colspan="8" class="empty">No drugs match.</td></tr>
				{/each}
			</tbody>
		</table>
	</div>
	<Pagination bind:page total={rows.length} size={PAGE_SIZE} />
</div>
