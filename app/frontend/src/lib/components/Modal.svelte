<script lang="ts">
	import type { Snippet } from 'svelte';
	import Icon from './Icon.svelte';

	let {
		open = $bindable(false),
		title,
		children,
		width = 520
	}: { open?: boolean; title: string; children: Snippet; width?: number } = $props();

	let dialog: HTMLDialogElement;

	$effect(() => {
		if (open && !dialog.open) dialog.showModal();
		if (!open && dialog.open) dialog.close();
	});
</script>

<dialog bind:this={dialog} onclose={() => (open = false)} style:width="{width}px">
	<header>
		<h2>{title}</h2>
		<button class="icon-btn" aria-label="Close" onclick={() => (open = false)}>
			<Icon name="close" />
		</button>
	</header>
	<div class="body">{@render children()}</div>
</dialog>

<style>
	dialog {
		border: 1px solid var(--border);
		border-radius: 12px;
		padding: 0;
		max-width: calc(100vw - 32px);
		box-shadow: 0 20px 50px rgba(16, 24, 40, 0.18);
	}
	dialog::backdrop {
		background: rgba(16, 24, 40, 0.35);
	}
	header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 16px 18px;
		border-bottom: 1px solid var(--border);
	}
	.body {
		padding: 18px;
	}
	.icon-btn {
		border: 0;
		background: none;
		cursor: pointer;
		color: var(--ink-2);
		padding: 4px;
		border-radius: 6px;
		display: grid;
	}
	.icon-btn:hover {
		background: var(--surface-2);
	}
</style>
