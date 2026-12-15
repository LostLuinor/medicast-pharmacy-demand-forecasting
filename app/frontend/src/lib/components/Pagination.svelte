<script lang="ts">
	import { fmtInt } from '#lib/format.ts';

	let { page = $bindable(1), total, size }: { page?: number; total: number; size: number } = $props();
	const pages = $derived(Math.max(1, Math.ceil(total / size)));
	const from = $derived(total === 0 ? 0 : (page - 1) * size + 1);
	const to = $derived(Math.min(total, page * size));

	$effect(() => {
		if (page > pages) page = pages;
	});
</script>

<div class="pager">
	<span class="muted small">{fmtInt(from)}–{fmtInt(to)} of {fmtInt(total)}</span>
	<div class="btns">
		<button class="btn small" disabled={page <= 1} onclick={() => (page -= 1)}>Previous</button>
		<span class="small">Page {page} of {pages}</span>
		<button class="btn small" disabled={page >= pages} onclick={() => (page += 1)}>Next</button>
	</div>
</div>

<style>
	.pager {
		display: flex;
		justify-content: space-between;
		align-items: center;
		padding: 12px 16px;
		border-top: 1px solid var(--border);
		gap: 12px;
		flex-wrap: wrap;
	}
	.btns {
		display: flex;
		gap: 10px;
		align-items: center;
	}
</style>
