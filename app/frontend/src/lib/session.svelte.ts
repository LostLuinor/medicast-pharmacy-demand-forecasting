/** The signed-in person, what they may do and which stores they may see (all decided by the server). */
import { api, ApiError } from './api';
import { filters } from './filters.svelte';
import type { Me, Permission, Store } from './types';

class Session {
	me = $state.raw<Me | null>(null);

	get user() {
		return this.me?.user ?? null;
	}

	get stores(): Store[] {
		return this.me?.stores ?? [];
	}

	can(permission: Permission) {
		return this.me?.permissions.includes(permission) ?? false;
	}

	private adopt(me: Me) {
		this.me = me;
		filters.restore(me);
	}

	/** Returns false when nobody is signed in. */
	async load(): Promise<boolean> {
		try {
			this.adopt(await api.get<Me>('/auth/me'));
			return true;
		} catch (err) {
			if (err instanceof ApiError && err.status === 401) {
				this.me = null;
				return false;
			}
			throw err;
		}
	}

	async signIn(email: string, password: string) {
		this.adopt(await api.post<Me>('/auth/login', { email, password }));
	}

	async signOut() {
		try {
			await api.post('/auth/logout');
		} finally {
			this.me = null;
		}
	}
}

export const session = new Session();
