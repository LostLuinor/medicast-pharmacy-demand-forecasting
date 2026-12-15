<script lang="ts" module>
	import { Chart, type ChartConfiguration } from 'chart.js/auto';

	// Chart chrome from the reference palette: recessive grid and axes, system sans.
	Chart.defaults.font.family = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
	Chart.defaults.font.size = 12;
	Chart.defaults.color = '#666666';
	Chart.defaults.borderColor = '#e7e7e7';
	Chart.defaults.maintainAspectRatio = false;
	Chart.defaults.plugins.legend.display = false;
	Chart.defaults.plugins.tooltip.backgroundColor = '#191919';
	Chart.defaults.plugins.tooltip.padding = 10;
	Chart.defaults.plugins.tooltip.cornerRadius = 6;
	Chart.defaults.plugins.tooltip.displayColors = false;
	Chart.defaults.elements.line.borderWidth = 2;
	Chart.defaults.elements.point.radius = 0;
	Chart.defaults.elements.point.hoverRadius = 5;
	Chart.defaults.elements.bar.borderRadius = 4;
</script>

<script lang="ts">
	let {
		config,
		height = 260,
		label
	}: { config: ChartConfiguration; height?: number; label: string } = $props();

	let canvas: HTMLCanvasElement;

	// Rebuild the chart whenever the config changes; destroy it on unmount.
	$effect(() => {
		const chart = new Chart(canvas, config);
		return () => chart.destroy();
	});
</script>

<div class="chart" style:height="{height}px" role="img" aria-label={label}>
	<canvas bind:this={canvas}></canvas>
</div>

<style>
	.chart {
		position: relative;
		width: 100%;
	}
</style>
