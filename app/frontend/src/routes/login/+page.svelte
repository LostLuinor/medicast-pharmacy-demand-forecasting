<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import { ROLE_LABEL } from '#lib/format.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { UserRole } from '#lib/types.ts';
	import { onMount } from 'svelte';

	let email = $state('');
	let password = $state('');
	let error = $state('');
	let busy = $state(false);
	let samples = $state<{ email: string; role: UserRole; scope: string }[]>([]);

	onMount(async () => {
		// Already signed in? Go straight to the app.
		try {
			if (await session.load()) return void goto('/', { replaceState: true });
			samples = await api.get('/auth/demo-accounts');
		} catch (err) {
			error = (err as Error).message;
		}
	});

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		error = '';
		busy = true;
		try {
			await session.signIn(email, password);
			await goto('/', { replaceState: true });
		} catch (err) {
			error = (err as Error).message;
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>Sign in · MediCast</title></svelte:head>

<main>
	<section class="brand-panel">
		<div class="logo"><span class="mark">+</span> MediCast</div>
		<h1>Pharmacy operations for every MediCast store.</h1>
		<p>Track stock, look after customers and see what's selling, for the stores you are responsible for.</p>
	</section>

	<section class="form-panel">
		<form class="card" onsubmit={submit}>
			<h2>Sign in</h2>

			<div class="field">
				<label for="email">Work email</label>
				<input id="email" class="input" type="email" autocomplete="username" bind:value={email} required />
			</div>

			<div class="field">
				<label for="password">Password</label>
				<input id="password" class="input" type="password" autocomplete="current-password" bind:value={password} required />
			</div>

			{#if error}<p class="error" role="alert">{error}</p>{/if}

			<button class="btn primary full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>

			{#if samples.length}
				<div class="demo">
					<div class="small muted">
						Local demo accounts. The password is <code>SEED_USER_PASSWORD</code> in <code>app/backend/.env</code>.
					</div>
					{#each samples as s (s.email)}
						<button type="button" class="demo-row" onclick={() => (email = s.email)}>
							<span>
								<strong>{ROLE_LABEL[s.role]}</strong>
								<span class="muted small">{s.email}</span>
							</span>
							<span class="muted small">{s.scope}</span>
						</button>
					{/each}
				</div>
			{/if}
		</form>
	</section>
</main>

<style>
	main {
		min-height: 100vh;
		display: grid;
		grid-template-columns: 1fr 1fr;
	}
	@media (max-width: 860px) {
		main {
			grid-template-columns: 1fr;
		}
		.brand-panel {
			display: none !important;
		}
	}
	.brand-panel {
		position: relative;
		background: linear-gradient(160deg, #0f766e 0%, #0b4f4a 100%);
		color: #fff;
		padding: 56px;
		display: flex;
		flex-direction: column;
		justify-content: center;
		gap: 16px;
	}
	.brand-panel h1 {
		font-size: 32px;
		max-width: 440px;
	}
	.brand-panel p {
		opacity: 0.85;
		max-width: 420px;
		margin: 0;
		font-size: 16px;
	}
	.logo {
		display: flex;
		align-items: center;
		gap: 10px;
		font-size: 20px;
		font-weight: 700;
		position: absolute;
		top: 40px;
	}
	.mark {
		display: grid;
		place-items: center;
		width: 34px;
		height: 34px;
		border-radius: 9px;
		background: #fff;
		color: var(--brand);
		font-size: 24px;
		font-weight: 800;
	}
	.form-panel {
		display: grid;
		place-items: center;
		padding: 32px 20px;
	}
	form {
		width: 100%;
		max-width: 420px;
		display: flex;
		flex-direction: column;
		gap: 14px;
		padding: 28px;
	}
	form h2 {
		font-size: 22px;
	}
	.full {
		width: 100%;
		justify-content: center;
		height: 40px;
	}
	.demo {
		border-top: 1px solid var(--border);
		padding-top: 12px;
		display: flex;
		flex-direction: column;
		gap: 2px;
	}
	.demo-row {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 10px;
		border: 0;
		background: none;
		padding: 6px 8px;
		border-radius: 6px;
		cursor: pointer;
		text-align: left;
	}
	.demo-row > span:first-child {
		display: flex;
		flex-direction: column;
		min-width: 0;
		overflow-wrap: anywhere;
	}
	.demo-row:hover {
		background: var(--surface-2);
	}
	code {
		background: var(--surface-2);
		padding: 1px 5px;
		border-radius: 4px;
	}
</style>
