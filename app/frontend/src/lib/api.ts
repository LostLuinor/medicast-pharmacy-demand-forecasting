/**
 * Data access layer. Every screen gets its data through these functions only.
 *
 * Today it reads a JSON snapshot of the database from /static/mock (exported by
 * app/backend/scripts/export_mock.py) and keeps writes (new customers, stock counts)
 * in localStorage. When the FastAPI backend is ready, only this file changes.
 */
import type {
	Customer,
	Drug,
	DrugWeek,
	Employee,
	InventoryItem,
	Meta,
	NewCustomer,
	Store,
	StoreWeek
} from './types';

const cache = new Map<string, Promise<unknown>>();

function load<T>(name: string): Promise<T> {
	let p = cache.get(name);
	if (!p) {
		p = fetch(`/mock/${name}.json`).then((r) => {
			if (!r.ok) throw new Error(`Could not load ${name} (${r.status})`);
			return r.json();
		});
		cache.set(name, p);
	}
	return p as Promise<T>;
}

// ---- local "writes" (mock only) ----
const LS_CUSTOMERS = 'medicast.mock.customers';
const LS_STOCK = 'medicast.mock.stock';

function readLocal<T>(key: string, fallback: T): T {
	try {
		const raw = localStorage.getItem(key);
		return raw ? (JSON.parse(raw) as T) : fallback;
	} catch {
		return fallback;
	}
}

function writeLocal(key: string, value: unknown) {
	localStorage.setItem(key, JSON.stringify(value));
}

// ---- reads ----
export const getMeta = () => load<Meta>('meta');
export const getStores = () => load<Store[]>('stores');
export const getDrugs = () => load<Drug[]>('drugs');
export const getEmployees = () => load<Employee[]>('employees');
export const getStoreWeeks = () => load<StoreWeek[]>('sales_store_week');
export const getDrugWeeks = () => load<DrugWeek[]>('sales_drug_week');

export async function getStoreByCode(code: string) {
	return (await getStores()).find((s) => s.code === code) ?? null;
}

export async function getDrugByCode(code: string) {
	return (await getDrugs()).find((d) => d.code === code) ?? null;
}

export async function getCustomers(): Promise<Customer[]> {
	const base = await load<Customer[]>('customers');
	return [...base, ...readLocal<Customer[]>(LS_CUSTOMERS, [])];
}

export async function getInventory(): Promise<InventoryItem[]> {
	const base = await load<InventoryItem[]>('inventory');
	const counts = readLocal<Record<string, number>>(LS_STOCK, {});
	return base.map((i) => (i.id in counts ? { ...i, current_stock: counts[i.id] } : i));
}

// ---- writes ----
export async function addCustomer(input: NewCustomer): Promise<Customer> {
	const all = await getCustomers();
	const id = Math.max(0, ...all.map((c) => c.id)) + 1;
	const customer: Customer = {
		...input,
		id,
		code: `C${String(id).padStart(5, '0')}`,
		created_on: new Date().toISOString().slice(0, 10)
	};
	writeLocal(LS_CUSTOMERS, [...readLocal<Customer[]>(LS_CUSTOMERS, []), customer]);
	return customer;
}

export async function setStockCount(inventoryId: number, count: number): Promise<void> {
	const counts = readLocal<Record<string, number>>(LS_STOCK, {});
	counts[inventoryId] = count;
	writeLocal(LS_STOCK, counts);
}

/** Demo login: any employee name with the shared password "demo". No password is stored. */
export async function login(name: string, password: string): Promise<Employee> {
	if (password !== 'demo') throw new Error('Incorrect name or password.');
	const wanted = name.trim().toLowerCase();
	const emp = (await getEmployees()).find((e) => e.full_name.toLowerCase() === wanted && e.is_active);
	if (!emp) throw new Error('Incorrect name or password.');
	return emp;
}
