<script lang="ts">
	import { filters, RANGE_PRESETS } from '#lib/filters.svelte.ts';
	import { fmtDate, fmtShortDate } from '#lib/format.ts';
	import { session } from '#lib/session.svelte.ts';
	import Dropdown from './Dropdown.svelte';
	import Icon from './Icon.svelte';

	let from = $state('');
	let to = $state('');

	const data = $derived(session.me?.data);
	const label = $derived.by(() => {
		if (filters.range === 'custom') return `${fmtShortDate(filters.dates.from)} – ${fmtDate(filters.dates.to)}`;
		return RANGE_PRESETS.find((p) => p.key === filters.range)?.label ?? 'Dates';
	});
	const invalid = $derived(!from || !to || from > to);
</script>

<Dropdown
	{label}
	ariaLabel="Date range"
	icon="calendar"
	width={270}
	active={filters.range !== '28d'}
	onopen={() => ({ from, to } = filters.dates)}
>
	{#snippet panel(close)}
		{#each RANGE_PRESETS as p (p.key)}
			<button
				type="button"
				class="preset"
				aria-pressed={filters.range === p.key}
				onclick={() => {
					filters.setRange(p.key);
					close();
				}}
			>
				{p.label}
				{#if filters.range === p.key}<Icon name="check" size={16} />{/if}
			</button>
		{/each}
		<form
			class="custom"
			onsubmit={(e) => {
				e.preventDefault();
				if (invalid) return;
				filters.setRange('custom', from, to);
				close();
			}}
		>
			<label>From <input class="input" type="date" min={data?.from} max={data?.to} bind:value={from} required /></label>
			<label>To <input class="input" type="date" min={data?.from} max={data?.to} bind:value={to} required /></label>
			<button class="btn small primary" disabled={invalid}>Apply custom dates</button>
			<p class="muted small">Sales data: {fmtDate(data?.from ?? null)} – {fmtDate(data?.to ?? null)}</p>
		</form>
	{/snippet}
</Dropdown>

<style>
	.preset {
		display: flex;
		justify-content: space-between;
		align-items: center;
		width: 100%;
		border: 0;
		background: none;
		padding: 7px 8px;
		border-radius: 6px;
		cursor: pointer;
		text-align: left;
	}
	.preset:hover {
		background: var(--surface-2);
	}
	.preset[aria-pressed='true'] {
		font-weight: 650;
	}
	.custom {
		border-top: 1px solid var(--border);
		margin-top: 6px;
		padding-top: 8px;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	label {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 8px;
		color: var(--ink-2);
		font-size: 13px;
	}
	label input {
		width: 170px;
	}
	p {
		margin: 0;
	}
</style>
