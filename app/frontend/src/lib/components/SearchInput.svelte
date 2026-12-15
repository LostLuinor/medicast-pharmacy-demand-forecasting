<script lang="ts">
	import Icon from './Icon.svelte';

	/** `value` follows the typing after a short pause, so searches are not sent on every key. */
	let { value = $bindable(''), placeholder = 'Search' }: { value?: string; placeholder?: string } = $props();

	let timer: ReturnType<typeof setTimeout>;
</script>

<div class="search">
	<Icon name="search" size={16} />
	<input
		class="input"
		type="search"
		maxlength="80"
		{placeholder}
		aria-label={placeholder}
		defaultValue={value}
		oninput={(e) => {
			const text = e.currentTarget.value;
			clearTimeout(timer);
			timer = setTimeout(() => (value = text), 250);
		}}
	/>
</div>

<style>
	.search {
		position: relative;
		display: flex;
		align-items: center;
		color: var(--ink-3);
		flex: 0 1 280px;
	}
	.search :global(svg) {
		position: absolute;
		left: 10px;
		pointer-events: none;
	}
	input {
		width: 100%;
		padding-left: 34px;
		color: var(--ink);
	}
</style>
