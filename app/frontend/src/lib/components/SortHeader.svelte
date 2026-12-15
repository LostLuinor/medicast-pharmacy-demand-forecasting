<script lang="ts" generics="K extends string">
	/** A column header that sorts its table. */
	let {
		key,
		label,
		sort,
		order,
		num = false,
		onsort
	}: { key: K; label: string; sort: K; order: 'asc' | 'desc'; num?: boolean; onsort: (key: K) => void } = $props();
</script>

<th class:num aria-sort={sort === key ? (order === 'asc' ? 'ascending' : 'descending') : 'none'}>
	<button type="button" onclick={() => onsort(key)}>
		{label}<span aria-hidden="true">{sort === key ? (order === 'asc' ? ' ↑' : ' ↓') : ''}</span>
	</button>
</th>

<style>
	button {
		border: 0;
		background: none;
		padding: 0;
		font: inherit;
		color: inherit;
		text-transform: inherit;
		letter-spacing: inherit;
		cursor: pointer;
	}
	button:hover {
		color: var(--ink);
	}
</style>
