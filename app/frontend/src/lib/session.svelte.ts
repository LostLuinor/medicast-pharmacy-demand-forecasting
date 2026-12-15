import type { Employee } from './types';

const KEY = 'medicast.session';

/** Signed-in worker and the store they are looking at. Admins can switch stores; others are fixed to their own. */
class Session {
	user = $state<Employee | null>(null);
	/** Selected store id; null = all stores (admins only). */
	storeId = $state<number | null>(null);

	constructor() {
		if (typeof localStorage === 'undefined') return;
		try {
			const saved = JSON.parse(localStorage.getItem(KEY) ?? 'null');
			if (saved?.user) {
				this.user = saved.user;
				this.storeId = saved.storeId ?? null;
			}
		} catch {
			localStorage.removeItem(KEY);
		}
	}

	get isAdmin() {
		return this.user?.role === 'admin';
	}

	signIn(user: Employee) {
		this.user = user;
		this.storeId = user.store_id;
		this.save();
	}

	signOut() {
		this.user = null;
		this.storeId = null;
		localStorage.removeItem(KEY);
	}

	selectStore(id: number | null) {
		if (!this.isAdmin) return;
		this.storeId = id;
		this.save();
	}

	private save() {
		localStorage.setItem(KEY, JSON.stringify({ user: this.user, storeId: this.storeId }));
	}
}

export const session = new Session();
