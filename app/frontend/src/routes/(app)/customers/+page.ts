import { getCustomers } from '#lib/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async () => ({ customers: await getCustomers() });
