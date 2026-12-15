import { getDrugs, getInventory } from '#lib/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async () => {
	const [inventory, drugs] = await Promise.all([getInventory(), getDrugs()]);
	return { inventory, drugs };
};
