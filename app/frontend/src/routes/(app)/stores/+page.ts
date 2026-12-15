import { getEmployees, getInventory, getStoreWeeks } from '#lib/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async () => {
	const [storeWeeks, inventory, employees] = await Promise.all([getStoreWeeks(), getInventory(), getEmployees()]);
	return { storeWeeks, inventory, employees };
};
