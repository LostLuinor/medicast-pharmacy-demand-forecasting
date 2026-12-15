<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '#lib/api.ts';
	import Icon, { type IconName } from '#lib/components/Icon.svelte';
	import Modal from '#lib/components/Modal.svelte';
	import { ROLE_LABEL, fmtDate, initials } from '#lib/format.ts';
	import { session } from '#lib/session.svelte.ts';
	import { toasts } from '#lib/toasts.svelte.ts';
	import type { Permission } from '#lib/types.ts';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	const nav: { href: string; label: string; icon: IconName; needs?: Permission }[] = [
		{ href: '/', label: 'Dashboard', icon: 'dashboard' },
		{ href: '/inventory', label: 'Inventory', icon: 'inventory' },
		{ href: '/drugs', label: 'Drugs', icon: 'drugs' },
		{ href: '/stores', label: 'Stores', icon: 'stores' },
		{ href: '/customers', label: 'Customers', icon: 'customers', needs: 'customers:read' },
		{ href: '/team', label: 'Team & access', icon: 'team', needs: 'staff:read' },
		{ href: '/prediction', label: 'Prediction', icon: 'prediction' }
	];

	const links = $derived(nav.filter((n) => !n.needs || session.can(n.needs)));
	const isActive = (href: string) =>
		href === '/' ? page.url.pathname === '/' : page.url.pathname.startsWith(href);
	const access = $derived(
		session.user?.all_stores
			? 'All stores'
			: session.stores.length === 1
				? session.stores[0].name
				: `${session.stores.length} stores`
	);

	let menuOpen = $state(false);

	async function signOut() {
		await session.signOut();
		await goto('/login', { replaceState: true });
	}

	// ---- change password ----
	let passwordOpen = $state(false);
	let current = $state('');
	let next = $state('');
	let repeat = $state('');
	let passwordError = $state('');

	function openPassword() {
		current = next = repeat = passwordError = '';
		passwordOpen = true;
	}

	async function savePassword(e: SubmitEvent) {
		e.preventDefault();
		if (next !== repeat) {
			passwordError = 'The two new passwords do not match.';
			return;
		}
		try {
			await api.post('/auth/password', { current_password: current, new_password: next });
			passwordOpen = false;
			toasts.show('Password changed.');
		} catch (err) {
			passwordError = (err as Error).message;
		}
	}
</script>

{#if session.me}
	<div class="shell">
		<header class="mobilebar">
			<button class="icon-btn" aria-label="Menu" aria-expanded={menuOpen} onclick={() => (menuOpen = !menuOpen)}>
				<Icon name={menuOpen ? 'close' : 'menu'} size={20} />
			</button>
			<a class="logo" href="/"><span class="mark">+</span> MediCast</a>
		</header>

		<aside class:open={menuOpen}>
			<a class="logo desktop" href="/"><span class="mark">+</span> MediCast</a>
			<nav>
				{#each links as item (item.href)}
					<a
						href={item.href}
						class:active={isActive(item.href)}
						aria-current={isActive(item.href) ? 'page' : undefined}
						onclick={() => (menuOpen = false)}
					>
						<Icon name={item.icon} />
						{item.label}
					</a>
				{/each}
			</nav>
			<p class="asof">Sales data up to {fmtDate(session.me.data.to)}</p>
			<div class="me">
				<div class="avatar">{initials(session.me.user.name)}</div>
				<div class="who">
					<div class="name">{session.me.user.name}</div>
					<div class="small muted">{ROLE_LABEL[session.me.user.role]} · {access}</div>
				</div>
			</div>
			<div class="actions">
				<button onclick={openPassword}><Icon name="key" size={15} /> Password</button>
				<button onclick={signOut}><Icon name="logout" size={15} /> Sign out</button>
			</div>
		</aside>

		<main>
			{#if session.stores.length === 0}
				<div class="card empty">You have not been given access to any store yet. Ask an administrator.</div>
			{:else}
				{@render children()}
			{/if}
		</main>
	</div>

	<Modal bind:open={passwordOpen} title="Change password" width={420}>
		<form class="stack" onsubmit={savePassword}>
			<div class="field">
				<label for="p-current">Current password</label>
				<input id="p-current" class="input" type="password" autocomplete="current-password" bind:value={current} required />
			</div>
			<div class="field">
				<label for="p-new">New password (at least 8 characters)</label>
				<input id="p-new" class="input" type="password" autocomplete="new-password" minlength="8" bind:value={next} required />
			</div>
			<div class="field">
				<label for="p-repeat">Repeat new password</label>
				<input id="p-repeat" class="input" type="password" autocomplete="new-password" minlength="8" bind:value={repeat} required />
			</div>
			{#if passwordError}<p class="error" role="alert">{passwordError}</p>{/if}
			<div class="form-actions">
				<button type="button" class="btn" onclick={() => (passwordOpen = false)}>Cancel</button>
				<button class="btn primary">Change password</button>
			</div>
		</form>
	</Modal>
{/if}

<style>
	.shell {
		display: grid;
		grid-template-columns: var(--sidebar-w) minmax(0, 1fr);
		min-height: 100vh;
	}
	aside {
		position: sticky;
		top: 0;
		height: 100vh;
		background: var(--surface);
		border-right: 1px solid var(--border);
		display: flex;
		flex-direction: column;
		padding: 18px 12px 12px;
		overflow-y: auto;
	}
	.logo {
		display: flex;
		align-items: center;
		gap: 10px;
		font-weight: 700;
		font-size: 18px;
		color: var(--ink);
		text-decoration: none;
	}
	.logo.desktop {
		padding: 4px 10px 20px;
	}
	.mark {
		display: grid;
		place-items: center;
		width: 30px;
		height: 30px;
		border-radius: 8px;
		background: var(--brand);
		color: #fff;
		font-size: 20px;
		font-weight: 800;
	}
	nav {
		display: flex;
		flex-direction: column;
		gap: 2px;
		flex: 1;
	}
	nav a {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 9px 10px;
		border-radius: 8px;
		color: var(--ink-2);
		font-weight: 550;
		text-decoration: none;
	}
	nav a:hover {
		background: var(--surface-2);
		color: var(--ink);
	}
	nav a.active {
		background: var(--brand-soft);
		color: var(--brand-strong);
	}
	.asof {
		margin: 12px 8px 8px;
		font-size: 12px;
		color: var(--ink-2);
	}
	.me {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 12px 8px 8px;
		border-top: 1px solid var(--border);
	}
	.avatar {
		flex: none;
		width: 34px;
		height: 34px;
		border-radius: 50%;
		display: grid;
		place-items: center;
		background: var(--brand-soft);
		color: var(--brand-strong);
		font-weight: 700;
		font-size: 13px;
	}
	.who {
		min-width: 0;
	}
	.who div {
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.who .name {
		font-weight: 600;
	}
	.actions {
		display: flex;
		gap: 4px;
	}
	.actions button {
		flex: 1;
		display: flex;
		align-items: center;
		justify-content: center;
		gap: 6px;
		border: 0;
		background: none;
		padding: 7px;
		border-radius: 6px;
		cursor: pointer;
		color: var(--ink-2);
		font-size: 13px;
	}
	.actions button:hover {
		background: var(--surface-2);
		color: var(--ink);
	}
	main {
		padding: 24px 28px 48px;
		max-width: 1440px;
		width: 100%;
		min-width: 0;
	}
	.mobilebar {
		display: none;
	}
	.icon-btn {
		border: 0;
		background: none;
		padding: 6px;
		display: grid;
		cursor: pointer;
	}
	@media (max-width: 900px) {
		.shell {
			grid-template-columns: minmax(0, 1fr);
			align-content: start;
		}
		.mobilebar {
			display: flex;
			align-items: center;
			gap: 12px;
			padding: 10px 16px;
			background: var(--surface);
			border-bottom: 1px solid var(--border);
		}
		aside {
			display: none;
			position: static;
			height: auto;
			border-right: 0;
			border-bottom: 1px solid var(--border);
		}
		aside.open {
			display: flex;
		}
		.logo.desktop {
			display: none;
		}
		main {
			padding: 16px 16px 40px;
		}
	}
</style>
