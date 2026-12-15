import type { ChartConfiguration, Plugin } from 'chart.js';
import { fmtCompact, fmtDate, fmtInt, fmtMonth, fmtShortDate } from './format';
import type { Granularity, TrendPoint } from './types';

// Reference palette: slot 1 for the series in focus, muted gray for the comparison period.
export const SERIES_1 = '#257de0';
export const COMPARE = '#a3adb3';
const GRID = '#e7e7e7';
const AXIS = '#c2c2c2';

export type Measure = 'units' | 'value';
type Fmt = (n: number) => string;

/** Vertical hairline that follows the pointer on time series. */
const crosshair: Plugin<'line'> = {
	id: 'crosshair',
	afterDraw(chart) {
		const active = chart.tooltip?.getActiveElements();
		if (!active?.length) return;
		const { ctx, chartArea } = chart;
		ctx.save();
		ctx.strokeStyle = AXIS;
		ctx.lineWidth = 1;
		ctx.beginPath();
		ctx.moveTo(active[0].element.x, chartArea.top);
		ctx.lineTo(active[0].element.x, chartArea.bottom);
		ctx.stroke();
		ctx.restore();
	}
};

export function bucketLabel(date: string, granularity: Granularity): string {
	return granularity === 'month' ? fmtMonth(date) : fmtShortDate(date);
}

export function bucketTitle(point: TrendPoint, granularity: Granularity): string {
	const name =
		granularity === 'month' ? fmtMonth(point.date) : granularity === 'week' ? `Week of ${fmtDate(point.date)}` : fmtDate(point.date);
	return point.partial ? `${name} (part of the ${granularity})` : name;
}

export function trendChart(
	points: TrendPoint[],
	measure: Measure,
	granularity: Granularity,
	fmt: Fmt = fmtInt
): ChartConfiguration<'line'> {
	const compare = points.some((p) => p[`prev_${measure}`] !== null);
	const single = points.length === 1;
	const line = (label: string, data: (number | null)[], color: string, fill: boolean) => ({
		label,
		data,
		borderColor: color,
		backgroundColor: fill ? 'rgba(37, 125, 224, 0.08)' : color,
		fill: fill ? ('origin' as const) : false,
		tension: 0.2,
		pointRadius: single ? 4 : 0,
		pointHoverRadius: 5,
		pointHoverBackgroundColor: color,
		pointHoverBorderColor: '#fff',
		pointHoverBorderWidth: 2
	});
	return {
		type: 'line',
		data: {
			labels: points.map((p) => p.date),
			datasets: [
				line('This period', points.map((p) => p[measure]), SERIES_1, true),
				...(compare ? [line('Previous period', points.map((p) => p[`prev_${measure}`]), COMPARE, false)] : [])
			]
		},
		options: {
			interaction: { mode: 'index', intersect: false },
			plugins: {
				tooltip: {
					usePointStyle: true,
					callbacks: {
						title: (items) => bucketTitle(points[items[0].dataIndex], granularity),
						label: (item) => `${fmt(Number(item.raw))}  ${item.dataset.label}`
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
						callback: (_v, i) => bucketLabel(points[i].date, granularity)
					}
				},
				y: {
					beginAtZero: true,
					grid: { color: GRID },
					border: { display: false },
					ticks: { maxTicksLimit: 5, callback: (v) => fmtCompact(Number(v)) }
				}
			}
		},
		plugins: [crosshair]
	};
}

/** Bars for one series across categories: one colour, value on hover and in the table view. */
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
		ticks: { maxTicksLimit: 5, precision: 0, callback: (v: string | number) => fmtCompact(Number(v)) }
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
					maxBarThickness: 20,
					borderSkipped: 'start'
				}
			]
		},
		options: {
			indexAxis: horizontal ? 'y' : 'x',
			plugins: {
				tooltip: { callbacks: { label: (item) => `${fmt(Number(item.raw))}  ${seriesLabel}` } }
			},
			scales: horizontal ? { x: valueAxis, y: catAxis } : { x: catAxis, y: valueAxis }
		}
	};
}
