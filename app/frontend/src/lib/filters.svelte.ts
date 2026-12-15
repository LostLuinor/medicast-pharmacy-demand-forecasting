/**
 * Filters shared by every screen (stores, dates, categories), remembered per user.
 * The server enforces access; this only narrows what is asked for.
 */
import type { Me } from './types';

export const RANGE_PRESETS = [
	{ key: '7d', label: 'Last 7 days', days: 7 },
	{ key: '28d', label: 'Last 28 days', days: 28 },
	{ key: '13w', label: 'Last 13 weeks', days: 91 },
	{ key: '26w', label: 'Last 26 weeks', days: 182 },
	{ key: '52w', label: 'Last 52 weeks', days: 364 },
	{ key: 'all', label: 'All time', days: null }
] as const;

export type RangeKey = (typeof RANGE_PRESETS)[number]['key'] | 'custom';
const DEFAULT_RANGE: RangeKey = '28d';

/** ISO date arithmetic without time zone surprises. */
export function addDays(iso: string, days: number): string {
	const d = new Date(`${iso}T00:00:00Z`);
	d.setUTCDate(d.getUTCDate() + days);
	return d.toISOString().slice(0, 10);
}

class Filters {
	/** Selected store ids; empty means every store the user may see. */
	storeIds = $state.raw<number[]>([]);
	range = $state<RangeKey>(DEFAULT_RANGE);
	customFrom = $state('');
	customTo = $state('');
	categories = $state.raw<string[]>([]);

	private key = '';
	private dataFrom = $state('');
	private dataTo = $state('');

	/** The dates the current range stands for, within the sales history. */
	get dates(): { from: string; to: string } {
		const first = this.dataFrom;
		const last = this.dataTo;
		if (this.range === 'custom' && this.customFrom && this.customTo) {
			return { from: this.customFrom, to: this.customTo };
		}
		const preset = RANGE_PRESETS.find((p) => p.key === this.range);
		if (!last) return { from: '', to: '' };
		if (!preset || preset.days === null) return { from: first, to: last };
		const from = addDays(last, 1 - preset.days);
		return { from: from < first ? first : from, to: last };
	}

	get isDefault() {
		return this.storeIds.length === 0 && this.range === DEFAULT_RANGE && this.categories.length === 0;
	}

	setStores(ids: number[]) {
		this.storeIds = ids;
		this.save();
	}

	setRange(range: RangeKey, from = '', to = '') {
		this.range = range;
		this.customFrom = from;
		this.customTo = to;
		this.save();
	}

	setCategories(categories: string[]) {
		this.categories = categories;
		this.save();
	}

	reset() {
		this.storeIds = [];
		this.range = DEFAULT_RANGE;
		this.customFrom = this.customTo = '';
		this.categories = [];
		this.save();
	}

	restore(me: Me) {
		this.dataFrom = me.data.from;
		this.dataTo = me.data.to;
		this.key = `medicast.filters.${me.user.id}`;
		let saved: Partial<{ storeIds: number[]; range: RangeKey; from: string; to: string; categories: string[] }> = {};
		try {
			saved = JSON.parse(localStorage.getItem(this.key) ?? '{}');
		} catch {
			localStorage.removeItem(this.key);
		}
		// Access may have changed since last time: drop stores the user no longer has.
		const allowed = new Set(me.stores.map((s) => s.id));
		this.storeIds = (saved.storeIds ?? []).filter((id) => allowed.has(id));
		this.range = saved.range ?? DEFAULT_RANGE;
		this.customFrom = saved.from ?? '';
		this.customTo = saved.to ?? '';
		this.categories = (saved.categories ?? []).filter((c) => me.categories.includes(c));
	}

	private save() {
		if (!this.key) return;
		localStorage.setItem(
			this.key,
			JSON.stringify({
				storeIds: this.storeIds,
				range: this.range,
				from: this.customFrom,
				to: this.customTo,
				categories: this.categories
			})
		);
	}
}

export const filters = new Filters();
