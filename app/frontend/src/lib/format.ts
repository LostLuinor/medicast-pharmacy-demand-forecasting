import type { InventoryItem, Role, StockStatus, StoreType } from './types';

const intFmt = new Intl.NumberFormat('en-IN');
const dateFmt = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const shortDateFmt = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short' });

export const fmtInt = (n: number) => intFmt.format(Math.round(n));

/** Indian compact currency: ₹4.2 L, ₹1.3 Cr. */
export function fmtINR(n: number): string {
	if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`;
	if (n >= 1e5) return `₹${(n / 1e5).toFixed(1)} L`;
	return `₹${intFmt.format(Math.round(n))}`;
}

export const fmtPrice = (n: number) => `₹${n.toFixed(2)}`;
export const fmtDate = (iso: string) => dateFmt.format(new Date(iso));
export const fmtShortDate = (iso: string) => shortDateFmt.format(new Date(iso));

export function fmtChange(curr: number, prev: number): { text: string; dir: 'up' | 'down' | 'flat' } {
	if (!prev) return { text: '—', dir: 'flat' };
	const pct = ((curr - prev) / prev) * 100;
	const dir = Math.abs(pct) < 0.5 ? 'flat' : pct > 0 ? 'up' : 'down';
	return { text: `${pct > 0 ? '+' : ''}${pct.toFixed(1)}%`, dir };
}

export const STORE_TYPE_LABEL: Record<StoreType, string> = {
	chain: 'Chain',
	independent: 'Independent',
	govt_generic: 'Govt. generic',
	hospital: 'Hospital'
};

export const ROLE_LABEL: Record<Role, string> = {
	admin: 'Admin',
	store_manager: 'Store manager',
	pharmacist: 'Pharmacist',
	assistant: 'Assistant'
};

export function stockStatus(i: Pick<InventoryItem, 'current_stock' | 'reorder_level'>): StockStatus {
	if (i.current_stock <= 0) return 'out';
	if (i.current_stock <= i.reorder_level) return 'low';
	return 'ok';
}

export const STATUS_LABEL: Record<StockStatus, string> = { out: 'Out of stock', low: 'Low stock', ok: 'In stock' };

/** Days the current stock lasts at the last-28-day sales rate. */
export function daysOfCover(i: Pick<InventoryItem, 'current_stock' | 'units_28d'>): number | null {
	const perDay = i.units_28d / 28;
	return perDay > 0 ? i.current_stock / perDay : null;
}

export function initials(name: string) {
	return name
		.split(/\s+/)
		.filter(Boolean)
		.slice(0, 2)
		.map((p) => p[0]?.toUpperCase())
		.join('');
}
