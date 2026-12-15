import type { StoreWeek } from './types';

/** Rows for the selected store, or all rows when storeId is null (all stores). */
export function inScope<T extends { store_id: number | null }>(rows: T[], storeId: number | null): T[] {
	return storeId === null ? rows : rows.filter((r) => r.store_id === storeId);
}

/** Sum store-week rows into one series per week, oldest first. */
export function weeklyTotals(rows: StoreWeek[]) {
	const byWeek = new Map<string, { units: number; value: number; closed_days: number }>();
	for (const r of rows) {
		const w = byWeek.get(r.week) ?? { units: 0, value: 0, closed_days: 0 };
		w.units += r.units;
		w.value += r.value;
		w.closed_days += r.closed_days;
		byWeek.set(r.week, w);
	}
	return [...byWeek.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([week, v]) => ({ week, ...v }));
}

/** Inventory rows already stocked on the data date (drops drugs that launch later). */
export function stockedBy<T extends { first_stocked_on: string }>(rows: T[], asOf: string): T[] {
	return rows.filter((r) => r.first_stocked_on <= asOf);
}

export const sum =(xs: number[]) => xs.reduce((a, b) => a + b, 0);

export const RANGES = [
	{ label: '3M', weeks: 13 },
	{ label: '6M', weeks: 26 },
	{ label: '1Y', weeks: 52 },
	{ label: 'All', weeks: Infinity }
] as const;
