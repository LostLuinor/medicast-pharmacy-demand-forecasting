<script lang="ts">
	import { goto } from '$app/navigation';
	import { getEmployees, login } from '#lib/api.ts';
	import { ROLE_LABEL } from '#lib/format.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { Employee } from '#lib/types.ts';

	let name = $state('');
	let password = $state('');
	let error = $state('');
	let busy = $state(false);
	let employees = $state<Employee[]>([]);

	$effect(() => {
		if (session.user) goto('/', { replaceState: true });
		getEmployees().then((e) => (employees = e));
	});

	// A few accounts to try, one per role.
	const samples = $derived(
		(['admin', 'store_manager', 'pharmacist'] as const)
			.map((r) => employees.find((e) => e.role === r))
			.filter((e): e is Employee => !!e)
	);

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		error = '';
		busy = true;
		try {
			session.signIn(await login(name, password));
			await goto('/', { replaceState: true });
		} catch (err) {
			error = err instanceof Error ? err.message : 'Sign-in failed.';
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
		<p>Track stock, look after customers and see what's selling, all in one place.</p>
	</section>

	<section class="form-panel">
		<form class="card" onsubmit={submit}>
			<h2>Sign in</h2>
			<p class="muted small">Use your full name as it appears in the staff list.</p>

			<div class="field">
				<label for="name">Name</label>
				<input id="name" class="input" list="staff" autocomplete="username" bind:value={name} required />
				<datalist id="staff">
					{#each employees as e (e.id)}<option value={e.full_name}></option>{/each}
				</datalist>
			</div>

			<div class="field">
				<label for="password">Password</label>
				<input id="password" class="input" type="password" autocomplete="current-password" bind:value={password} required />
			</div>

			{#if error}<p class="error" role="alert">{error}</p>{/if}

			<button class="btn primary full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>

			{#if samples.length}
				<div class="demo">
					<div class="small muted">Demo accounts (password <code>demo</code>)</div>
					{#each samples as s (s.id)}
						<button type="button" class="demo-row" onclick={() => ((name = s.full_name), (password = 'demo'))}>
							<span>{s.full_name}</span><span class="muted small">{ROLE_LABEL[s.role]}</span>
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
		padding: 32px;
	}
	form {
		width: 100%;
		max-width: 380px;
		display: flex;
		flex-direction: column;
		gap: 14px;
		padding: 28px;
	}
	form h2 {
		font-size: 22px;
	}
	form > p {
		margin: -8px 0 4px;
	}
	.full {
		width: 100%;
		justify-content: center;
		height: 40px;
	}
	.error {
		margin: 0;
		padding: 8px 10px;
		border-radius: var(--radius-sm);
		background: var(--critical-soft);
		color: var(--critical-ink);
		font-size: 13px;
	}
	.demo {
		border-top: 1px solid var(--border);
		padding-top: 12px;
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.demo-row {
		display: flex;
		justify-content: space-between;
		border: 0;
		background: none;
		padding: 6px 8px;
		border-radius: 6px;
		cursor: pointer;
		text-align: left;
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
