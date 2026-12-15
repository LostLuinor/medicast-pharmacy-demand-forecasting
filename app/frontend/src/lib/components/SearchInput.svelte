<script lang="ts">
	import Icon from './Icon.svelte';

	let { value = $bindable(''), placeholder = 'Search' }: { value?: string; placeholder?: string } = $props();
</script>

<div class="search">
	<Icon name="search" size={16} />
	<input class="input" type="search" {placeholder} aria-label={placeholder} bind:value />
</div>

<style>
	.search {
		position: relative;
		display: flex;
		align-items: center;
		color: var(--ink-3);
		flex: 1 1 240px;
	}
	.search :global(svg) {
		position: absolute;
		left: 10px;
		pointer-events: none;
	}
	input {
		width: 100%;
		padding-left: 34px;
	}
</style>
