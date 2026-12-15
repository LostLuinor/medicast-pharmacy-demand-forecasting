// Shapes mirror the Postgres tables (app/backend/app/models.py) so the mock layer can be swapped for the API.

export type StoreType = 'chain' | 'independent' | 'govt_generic' | 'hospital';
export type Role = 'admin' | 'store_manager' | 'pharmacist' | 'assistant';
export type Gender = 'female' | 'male' | 'other';
export type StockStatus = 'out' | 'low' | 'ok';

export interface Meta {
	organisation: string;
	hq_city: string;
	email: string;
	website: string;
	data_from: string;
	data_as_of: string;
}

export interface Store {
	id: number;
	code: string;
	name: string;
	store_type: StoreType;
	region: string;
	address_line: string;
	city: string;
	state: string;
	pincode: string;
	latitude: number;
	longitude: number;
	phone: string;
	catchment_population: number;
	lead_time_days: number;
	is_active: boolean;
}

export interface Drug {
	id: number;
	code: string;
	name: string;
	category: string;
	launch_date: string;
	shelf_life_weeks: number;
	list_price_inr: number;
	is_active: boolean;
}

export interface Employee {
	id: number;
	code: string;
	full_name: string;
	role: Role;
	store_id: number | null;
	email: string;
	phone: string;
	hired_on: string;
	is_active: boolean;
	has_login: boolean;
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
	store_id: number | null;
	created_on: string;
}

export type NewCustomer = Omit<Customer, 'id' | 'code' | 'created_on'>;

export interface InventoryItem {
	id: number;
	store_id: number;
	drug_id: number;
	current_stock: number;
	reorder_level: number;
	first_stocked_on: string;
	units_28d: number;
	stockout_days_28d: number;
}

export interface StoreWeek {
	store_id: number;
	week: string;
	units: number;
	value: number;
	closed_days: number;
}

export interface DrugWeek {
	drug_id: number;
	week: string;
	units: number;
}
