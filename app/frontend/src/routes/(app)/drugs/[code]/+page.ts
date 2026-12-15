import { error } from '@sveltejs/kit';
import { getDrugByCode, getDrugWeeks, getInventory } from '#lib/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params }) => {
	const drug = await getDrugByCode(params.code);
	if (!drug) error(404, `Drug ${params.code} not found`);
	const [weeks, inventory] = await Promise.all([getDrugWeeks(), getInventory()]);
	return {
		drug,
		weeks: weeks.filter((w) => w.drug_id === drug.id),
		inventory: inventory.filter((i) => i.drug_id === drug.id)
	};
};
