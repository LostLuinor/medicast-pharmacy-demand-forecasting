<script lang="ts">
	import { toasts } from '#lib/toasts.svelte.ts';
	import Icon from './Icon.svelte';
</script>

<div class="toaster" role="status" aria-live="polite">
	{#each toasts.items as t (t.id)}
		<div class="toast {t.tone}">
			<Icon name={t.tone === 'good' ? 'check' : 'alert'} size={16} />
			<span>{t.text}</span>
			<button aria-label="Dismiss" onclick={() => toasts.dismiss(t.id)}><Icon name="close" size={14} /></button>
		</div>
	{/each}
</div>

<style>
	.toaster {
		position: fixed;
		right: 20px;
		bottom: 20px;
		z-index: 100;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.toast {
		display: flex;
		align-items: center;
		gap: 10px;
		max-width: 420px;
		padding: 10px 14px;
		border-radius: var(--radius);
		box-shadow: 0 10px 28px rgba(16, 24, 40, 0.16);
		border: 1px solid var(--border);
		background: var(--surface);
	}
	.good {
		color: var(--good-ink);
	}
	.bad {
		color: var(--critical-ink);
	}
	button {
		border: 0;
		background: none;
		color: var(--ink-2);
		cursor: pointer;
		display: grid;
	}
</style>
