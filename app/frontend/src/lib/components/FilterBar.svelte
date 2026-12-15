<script lang="ts">
	import type { Snippet } from 'svelte';
	import { filters } from '#lib/filters.svelte.ts';
	import CategoryFilter from './CategoryFilter.svelte';
	import DateFilter from './DateFilter.svelte';
	import StoreFilter from './StoreFilter.svelte';

	/** The one row of filters above everything it applies to. */
	let {
		stores = false,
		dates = false,
		categories = false,
		children
	}: { stores?: boolean; dates?: boolean; categories?: boolean; children?: Snippet } = $props();
</script>

<div class="filterbar" role="group" aria-label="Filters">
	{#if stores}<StoreFilter />{/if}
	{#if dates}<DateFilter />{/if}
	{#if categories}<CategoryFilter />{/if}
	{@render children?.()}
	{#if !filters.isDefault}
		<button type="button" class="reset" onclick={() => filters.reset()}>Reset filters</button>
	{/if}
</div>

<style>
	.filterbar {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 10px;
		position: sticky;
		top: 0;
		z-index: 10;
		margin: 0 -28px 16px;
		padding: 10px 28px;
		background: rgba(245, 247, 248, 0.94);
		backdrop-filter: blur(6px);
		border-bottom: 1px solid var(--border);
	}
	.reset {
		border: 0;
		background: none;
		color: var(--brand);
		cursor: pointer;
		text-decoration: underline;
		font-size: 13px;
	}
	@media (max-width: 900px) {
		.filterbar {
			position: static;
			margin: 0 -16px 16px;
			padding: 10px 16px;
			backdrop-filter: none;
		}
	}
</style>
