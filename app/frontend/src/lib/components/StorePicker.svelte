<script lang="ts">
	import { STORE_TYPE_LABEL } from '#lib/format.ts';
	import type { Store, StoreType } from '#lib/types.ts';

	/** Searchable store checklist grouped by region. */
	let { stores, selected = $bindable<number[]>([]) }: { stores: Store[]; selected?: number[] } = $props();

	let search = $state('');
	const chosen = $derived(new Set(selected));
	const types = $derived([...new Set(stores.map((s) => s.store_type))] as StoreType[]);
	const groups = $derived.by(() => {
		const q = search.trim().toLowerCase();
		const byRegion = new Map<string, Store[]>();
		for (const s of stores) {
			if (q && !`${s.name} ${s.code} ${s.city} ${s.region}`.toLowerCase().includes(q)) continue;
			byRegion.set(s.region, [...(byRegion.get(s.region) ?? []), s]);
		}
		return [...byRegion.entries()].sort(([a], [b]) => a.localeCompare(b));
	});

	function set(ids: number[], on: boolean) {
		const next = new Set(chosen);
		for (const id of ids) {
			if (on) next.add(id);
			else next.delete(id);
		}
		selected = [...next];
	}
</script>

<input class="input search" type="search" placeholder="Search store, city or region" aria-label="Search stores" bind:value={search} />
<div class="types">
	<span class="muted small">Add all:</span>
	{#each types as t (t)}
		<button type="button" class="tag" onclick={() => set(stores.filter((s) => s.store_type === t).map((s) => s.id), true)}>
			{STORE_TYPE_LABEL[t]}
		</button>
	{/each}
</div>
<div class="list">
	{#each groups as [region, list] (region)}
		{@const picked = list.filter((s) => chosen.has(s.id)).length}
		<label class="row region">
			<input
				type="checkbox"
				checked={picked === list.length}
				indeterminate={picked > 0 && picked < list.length}
				onchange={(e) => set(list.map((s) => s.id), e.currentTarget.checked)}
			/>
			{region}
		</label>
		{#each list as s (s.id)}
			<label class="row store">
				<input type="checkbox" checked={chosen.has(s.id)} onchange={(e) => set([s.id], e.currentTarget.checked)} />
				<span>{s.name}</span><span class="muted small">{s.code}</span>
			</label>
		{/each}
	{:else}
		<div class="muted small none">No stores match.</div>
	{/each}
</div>

<style>
	.search {
		width: 100%;
	}
	.types {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		align-items: center;
		padding: 8px 2px 4px;
	}
	.tag {
		border: 1px solid var(--border);
		background: var(--surface-2);
		border-radius: 999px;
		padding: 2px 8px;
		font-size: 12px;
		cursor: pointer;
	}
	.tag:hover {
		border-color: var(--brand);
	}
	.list {
		max-height: 280px;
		overflow-y: auto;
		margin-top: 4px;
	}
	.row {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 5px 6px;
		border-radius: 6px;
		cursor: pointer;
	}
	.row:hover {
		background: var(--surface-2);
	}
	.region {
		font-weight: 650;
		font-size: 12.5px;
	}
	.store {
		padding-left: 26px;
	}
	.store span:last-child {
		margin-left: auto;
	}
	.none {
		padding: 12px;
	}
</style>
