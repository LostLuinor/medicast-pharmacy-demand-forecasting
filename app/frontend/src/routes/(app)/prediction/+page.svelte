<script lang="ts">
	import Icon from '#lib/components/Icon.svelte';
	import { fmtDate } from '#lib/format.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const planned = [
		{ title: 'Demand forecast', text: 'Expected daily units for each drug at your store over the next 28 days, with a likely range.' },
		{ title: 'Stock-out risk', text: 'Which items are likely to run out before the next delivery arrives, given the supplier lead time.' },
		{ title: 'Reorder suggestions', text: 'How much to order and when, so stock covers the forecast without overstocking.' },
		{ title: 'Accuracy tracking', text: 'How past forecasts compared with what actually sold.' }
	];
</script>

<svelte:head><title>Prediction · MediCast</title></svelte:head>

<div class="page-header">
	<div>
		<h1>Prediction</h1>
		<p>Demand forecasting for the 28 days after {fmtDate(data.meta.data_as_of)}</p>
	</div>
	<span class="soon">In design</span>
</div>

<div class="stack">
	<div class="card intro">
		<div class="icon"><Icon name="prediction" size={26} /></div>
		<div>
			<h2>This screen is being designed</h2>
			<p class="muted">It will be built last, once the forecasting model is ready. Planned sections:</p>
		</div>
	</div>

	<div class="grid two">
		{#each planned as p, i (p.title)}
			<div class="card placeholder">
				<div class="n">{i + 1}</div>
				<div>
					<h2>{p.title}</h2>
					<p class="muted">{p.text}</p>
				</div>
			</div>
		{/each}
	</div>
</div>

<style>
	.soon {
		padding: 4px 12px;
		border-radius: 999px;
		background: var(--warning-soft);
		color: var(--warning-ink);
		font-weight: 600;
		font-size: 13px;
	}
	.intro {
		display: flex;
		gap: 16px;
		align-items: center;
	}
	.intro p {
		margin: 4px 0 0;
	}
	.icon {
		width: 52px;
		height: 52px;
		border-radius: 12px;
		display: grid;
		place-items: center;
		background: var(--brand-soft);
		color: var(--brand-strong);
		flex: none;
	}
	.placeholder {
		display: flex;
		gap: 14px;
		border-style: dashed;
		box-shadow: none;
		background: var(--surface-2);
	}
	.placeholder p {
		margin: 6px 0 0;
	}
	.n {
		flex: none;
		width: 28px;
		height: 28px;
		border-radius: 50%;
		display: grid;
		place-items: center;
		border: 1px solid var(--border-strong);
		font-weight: 600;
		font-size: 13px;
		color: var(--ink-2);
	}
</style>
