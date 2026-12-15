<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import Icon, { type IconName } from '#lib/components/Icon.svelte';
	import { ROLE_LABEL, fmtDate, initials } from '#lib/format.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { LayoutProps } from './$types';

	let { data, children }: LayoutProps = $props();

	const nav: { href: string; label: string; icon: IconName }[] = [
		{ href: '/', label: 'Dashboard', icon: 'dashboard' },
		{ href: '/prediction', label: 'Prediction', icon: 'prediction' },
		{ href: '/inventory', label: 'Inventory', icon: 'inventory' },
		{ href: '/drugs', label: 'Drugs', icon: 'drugs' },
		{ href: '/customers', label: 'Customers', icon: 'customers' },
		{ href: '/stores', label: 'Stores', icon: 'stores' }
	];

	const isActive = (href: string) =>
		href === '/' ? page.url.pathname === '/' : page.url.pathname.startsWith(href);

	const homeStore = $derived(data.stores.find((s) => s.id === session.user?.store_id));

	function signOut() {
		session.signOut();
		goto('/login', { replaceState: true });
	}

	function onScopeChange(e: Event) {
		const v = (e.currentTarget as HTMLSelectElement).value;
		session.selectStore(v === '' ? null : Number(v));
	}
</script>

{#if session.user}
	<div class="shell">
		<aside>
			<a class="logo" href="/"><span class="mark">+</span> MediCast</a>
			<nav>
				{#each nav as item (item.href)}
					<a href={item.href} class:active={isActive(item.href)} aria-current={isActive(item.href) ? 'page' : undefined}>
						<Icon name={item.icon} />
						{item.label}
					</a>
				{/each}
			</nav>
			<div class="me">
				<div class="avatar">{initials(session.user.full_name)}</div>
				<div class="who">
					<div class="name">{session.user.full_name}</div>
					<div class="small muted">{ROLE_LABEL[session.user.role]}{homeStore ? ` · ${homeStore.name}` : ' · Head office'}</div>
				</div>
				<button class="icon-btn" title="Sign out" aria-label="Sign out" onclick={signOut}><Icon name="logout" /></button>
			</div>
		</aside>

		<div class="main">
			<header class="topbar">
				<div class="scope">
					<Icon name="stores" size={16} />
					{#if session.isAdmin}
						<label class="sr-only" for="scope">Store</label>
						<select id="scope" class="select" value={session.storeId ?? ''} onchange={onScopeChange}>
							<option value="">All stores ({data.stores.length})</option>
							{#each data.stores as s (s.id)}<option value={s.id}>{s.name} ({s.code})</option>{/each}
						</select>
					{:else}
						<strong>{homeStore?.name}</strong><span class="muted">({homeStore?.code})</span>
					{/if}
				</div>
				<div class="muted small">Sales data up to {fmtDate(data.meta.data_as_of)}</div>
			</header>
			<main>{@render children()}</main>
		</div>
	</div>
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
		padding: 18px 12px;
	}
	.logo {
		display: flex;
		align-items: center;
		gap: 10px;
		font-weight: 700;
		font-size: 18px;
		color: var(--ink);
		padding: 4px 10px 20px;
		text-decoration: none;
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
	.me {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 12px 8px 4px;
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
		flex: 1;
	}
	.who .name {
		font-weight: 600;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.who .small {
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.icon-btn {
		border: 0;
		background: none;
		color: var(--ink-2);
		cursor: pointer;
		padding: 6px;
		border-radius: 6px;
		display: grid;
	}
	.icon-btn:hover {
		background: var(--surface-2);
		color: var(--ink);
	}
	.topbar {
		position: sticky;
		top: 0;
		z-index: 5;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
		padding: 12px 28px;
		background: rgba(245, 247, 248, 0.92);
		backdrop-filter: blur(6px);
		border-bottom: 1px solid var(--border);
	}
	.scope {
		display: flex;
		align-items: center;
		gap: 8px;
		color: var(--ink-2);
	}
	.scope strong {
		color: var(--ink);
	}
	.scope select {
		min-width: 260px;
	}
	main {
		padding: 24px 28px 48px;
		max-width: 1440px;
	}
	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
	}
	@media (max-width: 900px) {
		.shell {
			grid-template-columns: 1fr;
		}
		aside {
			position: static;
			height: auto;
		}
		nav {
			flex-direction: row;
			flex-wrap: wrap;
		}
	}
</style>
