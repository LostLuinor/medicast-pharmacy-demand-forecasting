import { getCustomers, getDrugs, getInventory, getStoreWeeks } from '#lib/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async () => {
	const [inventory, storeWeeks, drugs, customers] = await Promise.all([
		getInventory(),
		getStoreWeeks(),
		getDrugs(),
		getCustomers()
	]);
	return { inventory, storeWeeks, drugs, customers };
};
