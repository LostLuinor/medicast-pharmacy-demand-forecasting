import { getDrugs, getInventory } from '#lib/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async () => {
	const [drugs, inventory] = await Promise.all([getDrugs(), getInventory()]);
	return { drugs, inventory };
};
