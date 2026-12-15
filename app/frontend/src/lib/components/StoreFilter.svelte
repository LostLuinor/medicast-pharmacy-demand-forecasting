<script lang="ts">
	import { filters } from '#lib/filters.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import Dropdown from './Dropdown.svelte';
	import Icon from './Icon.svelte';
	import StorePicker from './StorePicker.svelte';

	let draft = $state<number[]>([]);

	const stores = $derived(session.stores);
	const label = $derived.by(() => {
		const ids = new Set(filters.storeIds);
		if (!ids.size) return `All my stores (${stores.length})`;
		const picked = stores.filter((s) => ids.has(s.id));
		if (picked.length === 1) return picked[0].name;
		const region = picked[0]?.region;
		const wholeRegion = picked.every((s) => s.region === region) && picked.length === stores.filter((s) => s.region === region).length;
		return wholeRegion ? `${region} region (${picked.length})` : `${picked.length} stores`;
	});
</script>

{#if stores.length === 1}
	<span class="only"><Icon name="stores" size={15} /> <strong>{stores[0].name}</strong> <span class="muted">({stores[0].code})</span></span>
{:else}
	<Dropdown {label} ariaLabel="Stores" icon="stores" width={320} active={filters.storeIds.length > 0} onopen={() => (draft = [...filters.storeIds])}>
		{#snippet panel(close)}
			<StorePicker {stores} bind:selected={draft} />
			<div class="foot">
				<span class="muted small">{draft.length ? `${draft.length} selected` : 'None selected = all'}</span>
				<button type="button" class="btn small" onclick={() => (draft = [])}>Clear</button>
				<button
					type="button"
					class="btn small primary"
					onclick={() => {
						filters.setStores(draft.length === stores.length ? [] : draft);
						close();
					}}>Apply</button
				>
			</div>
		{/snippet}
	</Dropdown>
{/if}

<style>
	.only {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		height: 36px;
		padding: 0 4px;
	}
	.foot {
		display: flex;
		gap: 8px;
		align-items: center;
		padding-top: 8px;
		border-top: 1px solid var(--border);
	}
	.foot span {
		margin-right: auto;
	}
</style>
