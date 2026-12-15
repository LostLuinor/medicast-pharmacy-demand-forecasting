<script lang="ts">
	import type { Snippet } from 'svelte';
	import Icon from './Icon.svelte';

	/** Loading, error and refetch states. While refetching, the old content stays, dimmed. */
	let {
		query,
		children
	}: { query: { data: unknown; error: string; loading: boolean; reload: () => void }; children: Snippet } = $props();
</script>

{#if query.error}
	<div class="problem" role="alert">
		<Icon name="alert" size={16} />
		<span>{query.error}</span>
		<button class="btn small" onclick={() => query.reload()}>Try again</button>
	</div>
{/if}
{#if query.data}
	<div class="content" class:stale={query.loading} aria-busy={query.loading}>{@render children()}</div>
{:else if query.loading}
	<div class="card empty" role="status">Loading…</div>
{/if}

<style>
	.content {
		transition: opacity 0.15s;
	}
	.stale {
		opacity: 0.55;
	}
	.problem {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 10px 14px;
		margin-bottom: 16px;
		border-radius: var(--radius);
		background: var(--critical-soft);
		color: var(--critical-ink);
	}
	.problem button {
		margin-left: auto;
	}
</style>
