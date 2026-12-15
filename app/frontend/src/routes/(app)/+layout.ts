import { redirect } from '@sveltejs/kit';
import { getMeta, getStores } from '#lib/api.ts';
import { session } from '#lib/session.svelte.ts';
import type { LayoutLoad } from './$types';

// Every screen inside (app) requires a signed-in worker.
export const load: LayoutLoad = async () => {
	if (!session.user) redirect(307, '/login');
	const [meta, stores] = await Promise.all([getMeta(), getStores()]);
	return { meta, stores };
};
