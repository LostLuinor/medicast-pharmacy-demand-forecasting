import { ApiError, request } from './api';
import { session } from './session.svelte';

/**
 * Fetch whenever the URL changes. The previous result stays visible while the next one loads, and
 * an out-of-date request is cancelled. Call during component initialisation.
 */
export function useQuery<T>(url: () => string) {
	const target = $derived(url());
	let data = $state.raw<T | null>(null);
	let error = $state('');
	let loading = $state(true);
	let version = $state(0);

	$effect(() => {
		void version;
		const controller = new AbortController();
		loading = true;
		request<T>('GET', target, undefined, controller.signal).then(
			(result) => {
				data = result;
				error = '';
				loading = false;
			},
			(err: Error) => {
				if (controller.signal.aborted) return;
				error = err.message;
				data = null;
				loading = false;
				// Access may have been changed by an admin: fetch it again so the filters match.
				if (err instanceof ApiError && err.status === 403) void session.load();
			}
		);
		return () => controller.abort();
	});

	return {
		get data() {
			return data;
		},
		get error() {
			return error;
		},
		get loading() {
			return loading;
		},
		reload() {
			version += 1;
		}
	};
}
