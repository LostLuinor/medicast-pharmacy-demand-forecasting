/** Shapes returned by the API (app/backend/app/routers). */

export type StoreType = 'chain' | 'independent' | 'govt_generic' | 'hospital';
export type UserRole = 'admin' | 'area_manager' | 'store_manager' | 'pharmacist' | 'viewer';
export type Job = UserRole | 'assistant';
export type Gender = 'female' | 'male' | 'other';
export type StockStatus = 'out' | 'low' | 'ok';
export type Permission = 'stock:write' | 'customers:read' | 'customers:write' | 'staff:read' | 'users:manage';

export interface Store {
	id: number;
	code: string;
	name: string;
	city: string;
	state: string;
	region: string;
	store_type: StoreType;
}

export interface Me {
	user: {
		id: number;
		email: string;
		name: string;
		role: UserRole;
		home_store_id: number | null;
		all_stores: boolean;
	};
	permissions: Permission[];
	stores: Store[];
	categories: string[];
	data: { from: string; to: string };
}

export interface InventoryItem {
	id: number;
	store_id: number;
	drug_id: number;
	store_code: string;
	store_name: string;
	drug_code: string;
	drug_name: string;
	category: string;
	current_stock: number;
	reorder_level: number;
	last_updated_at: string;
	units_28d: number;
	units_period: number;
	value_period: number;
	stockout_days: number;
	days_of_cover: number | null;
	status: StockStatus;
}

export interface TrendPoint {
	date: string;
	units: number;
	value: number;
	partial: boolean;
	prev_units: number | null;
	prev_value: number | null;
}

export type Granularity = 'day' | 'week' | 'month';
export interface Totals {
	units: number | null;
	value: number | null;
}

export interface Dashboard {
	period: {
		from: string;
		to: string;
		days: number;
		previous: { from: string; to: string } | null;
		granularity: Granularity;
	};
	store_count: number;
	kpis: {
		units: number;
		value: number;
		prev_units: number | null;
		prev_value: number | null;
		stocked: number;
		low_stock: number;
		out_of_stock: number;
		stockout_days: number;
		customers: number | null;
		new_customers: number | null;
	};
	trend: TrendPoint[];
	categories: { category: string; units: number; value: number }[];
	top_drugs: { id: number; code: string; name: string; units: number; value: number }[];
	stores: { id: number; code: string; name: string; units: number; value: number; prev_units: number | null }[];
	alerts: InventoryItem[];
}

export interface InventoryPage {
	total: number;
	counts: Record<StockStatus, number>;
	items: InventoryItem[];
}

export interface Adjustment {
	id: number;
	old_count: number;
	new_count: number;
	note: string | null;
	created_at: string;
	store_name: string;
	drug_code: string;
	drug_name: string;
	counted_by: string | null;
}

export interface DrugRow {
	id: number;
	code: string;
	name: string;
	category: string;
	list_price: number;
	shelf_life_weeks: number;
	launch_date: string;
	stores_stocking: number;
	total_stock: number;
	units_period: number;
	value_period: number;
	low_stores: number;
	only_status: StockStatus | null;
}

export interface DrugDetail {
	drug: {
		id: number;
		code: string;
		name: string;
		category: string;
		launch_date: string;
		shelf_life_weeks: number;
		list_price: number;
	};
	period: { from: string; to: string; granularity: Granularity };
	totals: Totals;
	previous: Totals;
	trend: TrendPoint[];
	stores: InventoryItem[];
}

export interface StoreSummary extends Store {
	units: number;
	value: number;
	prev_units: number | null;
	items: number;
	low_items: number;
	staff: number;
}

export interface StaffMember {
	id: number;
	code: string;
	full_name: string;
	role: Job;
	phone: string | null;
	email: string;
	hired_on: string | null;
}

export interface StoreDetail {
	store: Store & {
		address_line: string;
		pincode: string;
		latitude: number;
		longitude: number;
		phone: string;
		catchment_population: number;
		lead_time_days: number;
	};
	period: { from: string; to: string; granularity: Granularity };
	totals: Totals;
	previous: Totals;
	stock: { items: number; low_items: number; stockout_days: number };
	customers: number | null;
	trend: TrendPoint[];
	monthly: { month: string; units: number; value: number; closed_days: number }[];
	best_sellers: { id: number; code: string; name: string; units: number; value: number }[];
	staff: StaffMember[] | null;
}

export interface Customer {
	id: number;
	code: string;
	full_name: string;
	phone: string | null;
	email: string | null;
	gender: Gender | null;
	birth_year: number | null;
	city: string | null;
	store_id: number;
	store_name: string;
	registered_on: string;
}

export interface CustomerPage {
	total: number;
	stats: {
		total: number;
		median_age: number | null;
		female: number;
		male: number;
		other: number;
		with_email: number;
		age_bands: { band: string; count: number }[];
	};
	items: Customer[];
}

export interface Person {
	employee_id: number | null;
	code: string | null;
	full_name: string;
	job: Job | null;
	email: string;
	phone: string | null;
	employed: boolean;
	home_store_id: number | null;
	home_store: string | null;
	user_id: number | null;
	user_role: UserRole | null;
	login_active: boolean | null;
	all_stores: boolean | null;
	last_login_at: string | null;
	store_ids: number[] | null;
}

export interface TeamPage {
	total: number;
	items: Person[];
}
