<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { ChartConfiguration } from 'chart.js';
	import Chart from './Chart.svelte';
	import Icon from './Icon.svelte';

	/** A chart with its title, controls, legend and a table view of the same numbers. */
	let {
		title,
		subtitle = '',
		config,
		columns,
		rows,
		height = 260,
		legend = [],
		empty = false,
		controls
	}: {
		title: string;
		subtitle?: string;
		config: ChartConfiguration<'line'> | ChartConfiguration<'bar'>;
		columns: string[];
		rows: (string | number)[][];
		height?: number;
		legend?: { label: string; color: string }[];
		empty?: boolean;
		controls?: Snippet;
	} = $props();

	let asTable = $state(false);
</script>

<div class="card">
	<div class="card-header">
		<div>
			<h2>{title}</h2>
			{#if subtitle}<p>{subtitle}</p>{/if}
		</div>
		<div class="controls">
			{@render controls?.()}
			<button type="button" class="btn small" aria-pressed={asTable} onclick={() => (asTable = !asTable)}>
				<Icon name={asTable ? 'prediction' : 'table'} size={14} />
				{asTable ? 'Chart' : 'Table'}
			</button>
		</div>
	</div>
	{#if empty}
		<div class="empty" style:height="{height}px">Nothing to show for these filters.</div>
	{:else if asTable}
		<div class="table-wrap scroll" style:max-height="{height}px">
			<table class="data">
				<thead>
					<tr>{#each columns as c, i (c)}<th class:num={i > 0}>{c}</th>{/each}</tr>
				</thead>
				<tbody>
					{#each rows as row, r (r)}
						<tr>{#each row as cell, i (i)}<td class:num={i > 0}>{cell}</td>{/each}</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{:else}
		{#if legend.length > 1}
			<div class="legend">
				{#each legend as l (l.label)}<span><i style:background={l.color}></i>{l.label}</span>{/each}
			</div>
		{/if}
		<Chart {config} {height} label={title} />
	{/if}
</div>

<style>
	.controls {
		display: flex;
		gap: 8px;
		flex-wrap: wrap;
		justify-content: flex-end;
	}
	.card-header {
		flex-wrap: wrap;
	}
	.legend {
		display: flex;
		gap: 16px;
		font-size: 12.5px;
		color: var(--ink-2);
		margin-bottom: 8px;
	}
	.legend span {
		display: inline-flex;
		align-items: center;
		gap: 6px;
	}
	.legend i {
		width: 14px;
		height: 2px;
		display: inline-block;
	}
	.scroll {
		overflow-y: auto;
	}
</style>
