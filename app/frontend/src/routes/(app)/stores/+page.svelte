<script lang="ts">
	import Icon from '#lib/components/Icon.svelte';
	import SearchInput from '#lib/components/SearchInput.svelte';
	import { STORE_TYPE_LABEL, fmtChange, fmtInt, stockStatus } from '#lib/format.ts';
	import { stockedBy } from '#lib/scope.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { StoreType } from '#lib/types.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	let search = $state('');
	let region = $state('');
	let type = $state<StoreType | ''>('');

	const regions = $derived([...new Set(data.stores.map((s) => s.region))].sort());
	const allWeeks = $derived([...new Set(data.storeWeeks.map((w) => w.week))].sort());
	const last4 = $derived(new Set(allWeeks.slice(-4)));
	const prev4 = $derived(new Set(allWeeks.slice(-8, -4)));

	const stats = $derived.by(() => {
		const m = new Map<number, { units: number; prev: number; low: number; items: number; staff: number }>();
		const get = (id: number) => m.get(id) ?? (m.set(id, { units: 0, prev: 0, low: 0, items: 0, staff: 0 }), m.get(id)!);
		for (const w of data.storeWeeks) {
			if (last4.has(w.week)) get(w.store_id).units += w.units;
			if (prev4.has(w.week)) get(w.store_id).prev += w.units;
		}
		for (const i of stockedBy(data.inventory, data.meta.data_as_of)) {
			const t = get(i.store_id);
			t.items += 1;
			if (stockStatus(i) !== 'ok') t.low += 1;
		}
		for (const e of data.employees) if (e.store_id !== null) get(e.store_id).staff += 1;
		return m;
	});

	const shown = $derived.by(() => {
		const q = search.trim().toLowerCase();
		return data.stores
			.filter(
				(s) =>
					(!region || s.region === region) &&
					(!type || s.store_type === type) &&
					(!q || `${s.name} ${s.code} ${s.city} ${s.state}`.toLowerCase().includes(q))
			)
			.sort((a, b) => (a.id === session.user?.store_id ? -1 : b.id === session.user?.store_id ? 1 : a.id - b.id));
	});
</script>

<svelte:head><title>Stores · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Stores</h1>
		<p>{data.stores.length} MediCast stores across {regions.length} regions. Open a store to see its full sales history.</p>
	</div>
</div>

<div class="toolbar">
	<SearchInput bind:value={search} placeholder="Search store, city or code" />
	<select class="select" bind:value={region} aria-label="Region">
		<option value="">All regions</option>
		{#each regions as r (r)}<option value={r}>{r}</option>{/each}
	</select>
	<select class="select" bind:value={type} aria-label="Store type">
		<option value="">All types</option>
		{#each Object.entries(STORE_TYPE_LABEL) as [k, l] (k)}<option value={k}>{l}</option>{/each}
	</select>
</div>

<div class="cards">
	{#each shown as s (s.id)}
		{@const t = stats.get(s.id)}
		{@const ch = fmtChange(t?.units ?? 0, t?.prev ?? 0)}
		<a class="card store" href="/stores/{s.code}" class:mine={s.id === session.user?.store_id}>
			<div class="top">
				<div>
					<h2>{s.name}</h2>
					<div class="small muted"><Icon name="pin" size={12} /> {s.city}, {s.state} · {s.region}</div>
				</div>
				<span class="type">{STORE_TYPE_LABEL[s.store_type]}</span>
			</div>
			<dl>
				<div><dt>Units (4 wk)</dt><dd>{fmtInt(t?.units ?? 0)} <span class="ch {ch.dir}">{ch.text}</span></dd></div>
				<div><dt>Low / out</dt><dd>{fmtInt(t?.low ?? 0)} <span class="muted small">of {fmtInt(t?.items ?? 0)}</span></dd></div>
				<div><dt>Staff</dt><dd>{t?.staff ?? 0}</dd></div>
			</dl>
			{#if s.id === session.user?.store_id}<div class="you small">Your store</div>{/if}
		</a>
	{:else}
		<div class="card empty">No stores match.</div>
	{/each}
</div>

<style>
	.cards {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
		gap: 16px;
	}
	.store {
		display: flex;
		flex-direction: column;
		gap: 14px;
		color: inherit;
		text-decoration: none;
		position: relative;
		transition: border-color 0.15s;
	}
	.store:hover {
		border-color: var(--brand);
		text-decoration: none;
	}
	.store.mine {
		border-color: var(--brand);
	}
	.top {
		display: flex;
		justify-content: space-between;
		gap: 10px;
		align-items: flex-start;
	}
	.top h2 {
		margin-bottom: 3px;
	}
	.type {
		font-size: 12px;
		padding: 2px 8px;
		border-radius: 999px;
		background: var(--surface-2);
		border: 1px solid var(--border);
		white-space: nowrap;
	}
	dl {
		display: grid;
		grid-template-columns: repeat(3, 1fr);
		gap: 8px;
		margin: 0;
	}
	dt {
		font-size: 12px;
		color: var(--ink-2);
	}
	dd {
		margin: 2px 0 0;
		font-weight: 600;
	}
	.ch {
		font-size: 11.5px;
		font-weight: 600;
	}
	.ch.up {
		color: var(--good-ink);
	}
	.ch.down {
		color: var(--critical-ink);
	}
	.ch.flat {
		color: var(--ink-2);
	}
	.you {
		position: absolute;
		top: -10px;
		right: 14px;
		background: var(--brand);
		color: #fff;
		padding: 1px 8px;
		border-radius: 999px;
		font-weight: 600;
	}
</style>
