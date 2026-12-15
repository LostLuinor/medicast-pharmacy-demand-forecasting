import type { Job, StockStatus, StoreType } from './types';

const intFmt = new Intl.NumberFormat('en-IN');
const dateFmt = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const shortDateFmt = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short' });
const monthFmt = new Intl.DateTimeFormat('en-IN', { month: 'short', year: 'numeric' });
const dateTimeFmt = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' });

export const fmtInt = (n: number) => intFmt.format(Math.round(n));

/** Indian compact currency: ₹4.2 L, ₹1.3 Cr. */
export function fmtINR(n: number): string {
	if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`;
	if (n >= 1e5) return `₹${(n / 1e5).toFixed(1)} L`;
	return `₹${intFmt.format(Math.round(n))}`;
}

/** Short axis numbers in Indian units. */
export function fmtCompact(n: number): string {
	if (n >= 1e7) return `${+(n / 1e7).toFixed(1)} Cr`;
	if (n >= 1e5) return `${+(n / 1e5).toFixed(1)} L`;
	if (n >= 1e3) return `${+(n / 1e3).toFixed(1)}K`;
	return String(n);
}

export const fmtPrice = (n: number) => `₹${n.toFixed(2)}`;
export const fmtDate = (iso: string | null) => (iso ? dateFmt.format(new Date(iso)) : '—');
export const fmtShortDate = (iso: string) => shortDateFmt.format(new Date(iso));
export const fmtMonth = (iso: string) => monthFmt.format(new Date(iso));
export const fmtDateTime = (iso: string | null) => (iso ? dateTimeFmt.format(new Date(iso)) : 'Never');

export interface Change {
	text: string;
	dir: 'up' | 'down' | 'flat';
}

/** Change against the previous period, or null when there is nothing to compare with. */
export function fmtChange(curr: number | null, prev: number | null): Change | null {
	if (curr === null || !prev) return null;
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

export const ROLE_LABEL: Record<Job, string> = {
	admin: 'Admin',
	area_manager: 'Area manager',
	store_manager: 'Store manager',
	pharmacist: 'Pharmacist',
	assistant: 'Assistant',
	viewer: 'Viewer (read only)'
};

export const STATUS_LABEL: Record<StockStatus, string> = { out: 'Out of stock', low: 'Low stock', ok: 'In stock' };

export function initials(name: string) {
	return name
		.split(/\s+/)
		.filter(Boolean)
		.slice(0, 2)
		.map((p) => p[0]?.toUpperCase())
		.join('');
}
