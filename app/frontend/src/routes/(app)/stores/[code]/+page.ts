import { error } from '@sveltejs/kit';
import { getCustomers, getDrugs, getEmployees, getInventory, getStoreByCode, getStoreWeeks } from '#lib/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params }) => {
	const store = await getStoreByCode(params.code);
	if (!store) error(404, `Store ${params.code} not found`);
	const [weeks, inventory, employees, customers, drugs] = await Promise.all([
		getStoreWeeks(),
		getInventory(),
		getEmployees(),
		getCustomers(),
		getDrugs()
	]);
	return {
		store,
		drugs,
		weeks: weeks.filter((w) => w.store_id === store.id),
		inventory: inventory.filter((i) => i.store_id === store.id),
		staff: employees.filter((e) => e.store_id === store.id),
		customerCount: customers.filter((c) => c.store_id === store.id).length
	};
};
