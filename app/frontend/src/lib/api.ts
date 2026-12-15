/** The only place that talks to the FastAPI backend. The session travels in an HttpOnly cookie. */
import { goto } from '$app/navigation';

export type Params = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

export class ApiError extends Error {
	constructor(
		message: string,
		readonly status: number
	) {
		super(message);
	}
}

export function apiUrl(path: string, params: Params = {}): string {
	const query = new URLSearchParams();
	for (const [key, value] of Object.entries(params)) {
		if (value === null || value === undefined || value === '') continue;
		for (const v of Array.isArray(value) ? value : [value]) query.append(key, String(v));
	}
	const qs = query.toString();
	return `/api${path}${qs ? `?${qs}` : ''}`;
}

function messageFrom(body: unknown, status: number): string {
	const detail = (body as { detail?: unknown } | null)?.detail;
	if (typeof detail === 'string') return detail;
	// FastAPI validation errors: [{ loc, msg }]
	if (Array.isArray(detail) && detail.length) {
		const first = detail[0] as { loc?: (string | number)[]; msg?: string };
		const msg = String(first.msg ?? 'Invalid value').replace(/^Value error, /, '');
		const field = first.loc?.at(-1);
		return field && field !== 'body' ? `${String(field).replaceAll('_', ' ')}: ${msg}` : msg;
	}
	return status >= 500 ? 'The server had a problem. Is the backend running?' : `Request failed (${status}).`;
}

export async function request<T>(method: string, url: string, body?: unknown, signal?: AbortSignal): Promise<T> {
	let response: Response;
	try {
		response = await fetch(url, {
			method,
			signal,
			// The custom header is required for writes (it blocks cross-site requests).
			headers: { 'X-Requested-With': 'medicast', ...(body ? { 'Content-Type': 'application/json' } : {}) },
			body: body ? JSON.stringify(body) : undefined
		});
	} catch (err) {
		if (signal?.aborted) throw err;
		throw new ApiError('Cannot reach the server.', 0);
	}
	const data = response.status === 204 ? null : await response.json().catch(() => null);
	if (!response.ok) {
		// An expired session anywhere sends the user back to sign in.
		if (response.status === 401 && !url.startsWith('/api/auth/')) void goto('/login', { replaceState: true });
		throw new ApiError(messageFrom(data, response.status), response.status);
	}
	return data as T;
}

export const api = {
	get: <T>(path: string, params?: Params) => request<T>('GET', apiUrl(path, params)),
	post: <T>(path: string, body?: unknown) => request<T>('POST', apiUrl(path), body),
	put: <T>(path: string, body: unknown) => request<T>('PUT', apiUrl(path), body),
	patch: <T>(path: string, body: unknown) => request<T>('PATCH', apiUrl(path), body)
};
