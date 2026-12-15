<script lang="ts">
	import type { Snippet } from 'svelte';
	import Icon, { type IconName } from './Icon.svelte';

	let {
		label,
		icon,
		active = false,
		width = 280,
		ariaLabel,
		onopen,
		panel
	}: {
		label: string;
		icon?: IconName;
		active?: boolean;
		width?: number;
		ariaLabel: string;
		onopen?: () => void;
		panel: Snippet<[() => void]>;
	} = $props();

	let open = $state(false);
	let root: HTMLDivElement;
	let trigger: HTMLButtonElement;

	function toggle() {
		open = !open;
		if (open) onopen?.();
	}

	function close() {
		open = false;
		trigger.focus();
	}
</script>

<svelte:window
	onpointerdown={(e) => {
		if (open && !root.contains(e.target as Node)) open = false;
	}}
	onkeydown={(e) => {
		if (open && e.key === 'Escape') close();
	}}
/>

<div class="dropdown" bind:this={root}>
	<button
		bind:this={trigger}
		type="button"
		class="btn trigger"
		class:active
		aria-expanded={open}
		aria-label="{ariaLabel}: {label}"
		onclick={toggle}
	>
		{#if icon}<Icon name={icon} size={15} />{/if}
		<span class="label">{label}</span>
		<Icon name="chevron_down" size={14} />
	</button>
	{#if open}
		<div class="panel" style:width="{width}px">{@render panel(close)}</div>
	{/if}
</div>

<style>
	.dropdown {
		position: relative;
	}
	.trigger {
		max-width: 280px;
		font-weight: 500;
	}
	.trigger.active {
		border-color: var(--brand);
		background: var(--brand-soft);
		color: var(--brand-strong);
	}
	.label {
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.panel {
		position: absolute;
		top: calc(100% + 6px);
		left: 0;
		z-index: 30;
		max-width: calc(100vw - 32px);
		background: var(--surface);
		border: 1px solid var(--border-strong);
		border-radius: var(--radius);
		box-shadow: 0 12px 32px rgba(16, 24, 40, 0.14);
		padding: 8px;
	}
	/* Phones: open as a sheet so it never runs off the screen. */
	@media (max-width: 600px) {
		.panel {
			position: fixed;
			top: auto;
			bottom: 12px;
			left: 12px;
			width: calc(100vw - 24px) !important;
			max-height: 80vh;
			overflow-y: auto;
		}
	}
</style>
