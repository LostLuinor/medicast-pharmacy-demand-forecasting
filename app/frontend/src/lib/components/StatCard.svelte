<script lang="ts">
	import type { Change } from '#lib/format.ts';

	let {
		label,
		value,
		hint = '',
		change = null,
		upIsGood = true
	}: {
		label: string;
		value: string;
		hint?: string;
		change?: Change | null;
		upIsGood?: boolean;
	} = $props();

	const tone = $derived(
		!change || change.dir === 'flat' ? 'flat' : (change.dir === 'up') === upIsGood ? 'good' : 'bad'
	);
</script>

<div class="card stat">
	<div class="label">{label}</div>
	<div class="value">{value}</div>
	{#if change || hint}
		<div class="foot">
			{#if change}
				<span class="change {tone}">{change.dir === 'up' ? '▲' : change.dir === 'down' ? '▼' : ''} {change.text}</span>
			{/if}
			{#if hint}<span class="muted">{hint}</span>{/if}
		</div>
	{/if}
</div>

<style>
	.stat {
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.label {
		color: var(--ink-2);
		font-size: 13px;
		font-weight: 550;
	}
	.value {
		font-size: 26px;
		font-weight: 650;
		letter-spacing: -0.01em;
	}
	.foot {
		display: flex;
		gap: 8px;
		font-size: 12.5px;
		flex-wrap: wrap;
	}
	.change {
		font-weight: 600;
	}
	.change.good {
		color: var(--good-ink);
	}
	.change.bad {
		color: var(--critical-ink);
	}
	.change.flat {
		color: var(--ink-2);
	}
</style>
