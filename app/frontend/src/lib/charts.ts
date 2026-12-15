import type { ChartConfiguration } from 'chart.js';
import { fmtInt, fmtShortDate } from './format';

// Validated reference palette: slot 1 for single-series charts.
export const SERIES_1 = '#257de0';
const GRID = '#e7e7e7';
const AXIS = '#c2c2c2';

type Fmt = (n: number) => string;

/** Single-series time line with a crosshair-style tooltip. */
export function lineChart(
	weeks: string[],
	values: number[],
	seriesLabel: string,
	fmt: Fmt = fmtInt
): ChartConfiguration<'line'> {
	return {
		type: 'line',
		data: {
			labels: weeks,
			datasets: [
				{
					label: seriesLabel,
					data: values,
					borderColor: SERIES_1,
					backgroundColor: 'rgba(37, 125, 224, 0.08)',
					fill: 'origin',
					tension: 0.25,
					pointHoverBackgroundColor: SERIES_1,
					pointHoverBorderColor: '#fff',
					pointHoverBorderWidth: 2,
					pointHoverRadius: 6
				}
			]
		},
		options: {
			interaction: { mode: 'index', intersect: false },
			plugins: {
				tooltip: {
					callbacks: {
						title: (items) => `Week of ${fmtShortDate(String(items[0].label))}`,
						label: (item) => `${seriesLabel}: ${fmt(Number(item.raw))}`
					}
				}
			},
			scales: {
				x: {
					grid: { display: false },
					border: { color: AXIS },
					ticks: {
						maxTicksLimit: 8,
						maxRotation: 0,
						callback(_v, i) {
							return fmtShortDate(weeks[i]);
						}
					}
				},
				y: {
					beginAtZero: true,
					grid: { color: GRID },
					border: { display: false },
					ticks: { maxTicksLimit: 5, callback: (v) => fmt(Number(v)) }
				}
			}
		}
	};
}

/** Horizontal bars for ranked categories (single series, one colour). */
export function barChart(
	labels: string[],
	values: number[],
	seriesLabel: string,
	{ horizontal = true, fmt = fmtInt }: { horizontal?: boolean; fmt?: Fmt } = {}
): ChartConfiguration<'bar'> {
	const valueAxis = {
		beginAtZero: true,
		grid: { color: GRID },
		border: { display: false },
		ticks: { maxTicksLimit: 5, callback: (v: string | number) => fmt(Number(v)) }
	};
	const catAxis = { grid: { display: false }, border: { color: AXIS }, ticks: { autoSkip: false } };
	return {
		type: 'bar',
		data: {
			labels,
			datasets: [
				{
					label: seriesLabel,
					data: values,
					backgroundColor: SERIES_1,
					hoverBackgroundColor: '#1b64be',
					maxBarThickness: 22,
					borderSkipped: 'start'
				}
			]
		},
		options: {
			indexAxis: horizontal ? 'y' : 'x',
			plugins: {
				tooltip: { callbacks: { label: (item) => `${seriesLabel}: ${fmt(Number(item.raw))}` } }
			},
			scales: horizontal ? { x: valueAxis, y: catAxis } : { x: catAxis, y: valueAxis }
		}
	};
}
