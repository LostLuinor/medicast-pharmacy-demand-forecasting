<script lang="ts">
	import { filters } from '#lib/filters.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import Dropdown from './Dropdown.svelte';

	let draft = $state<string[]>([]);

	const label = $derived(
		filters.categories.length === 0
			? 'All categories'
			: filters.categories.length === 1
				? filters.categories[0]
				: `${filters.categories.length} categories`
	);
</script>

<Dropdown {label} ariaLabel="Drug categories" icon="drugs" width={300} active={filters.categories.length > 0} onopen={() => (draft = [...filters.categories])}>
	{#snippet panel(close)}
		<div class="list">
			{#each session.me?.categories ?? [] as c (c)}
				<label><input type="checkbox" value={c} bind:group={draft} /> {c}</label>
			{/each}
		</div>
		<div class="foot">
			<button type="button" class="btn small" onclick={() => (draft = [])}>Clear</button>
			<button
				type="button"
				class="btn small primary"
				onclick={() => {
					filters.setCategories(draft);
					close();
				}}>Apply</button
			>
		</div>
	{/snippet}
</Dropdown>

<style>
	.list {
		max-height: 300px;
		overflow-y: auto;
	}
	label {
		display: flex;
		gap: 8px;
		align-items: center;
		padding: 5px 6px;
		border-radius: 6px;
		cursor: pointer;
	}
	label:hover {
		background: var(--surface-2);
	}
	.foot {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
		padding-top: 8px;
		border-top: 1px solid var(--border);
	}
</style>
