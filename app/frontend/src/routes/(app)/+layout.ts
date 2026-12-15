import { redirect } from '@sveltejs/kit';
import { session } from '#lib/session.svelte.ts';
import type { LayoutLoad } from './$types';

// Every screen inside (app) requires a signed-in user. The API enforces this too.
export const load: LayoutLoad = async () => {
	if (!session.me && !(await session.load())) redirect(307, '/login');
};
