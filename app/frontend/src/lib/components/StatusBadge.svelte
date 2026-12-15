<script lang="ts">
	import Icon from './Icon.svelte';
	import { STATUS_LABEL } from '#lib/format.ts';
	import type { StockStatus } from '#lib/types.ts';

	let { status }: { status: StockStatus } = $props();
	const icon = $derived(status === 'out' ? 'x_circle' : status === 'low' ? 'alert' : 'check');
</script>

<!-- Status is never color alone: icon + label + color. -->
<span class="badge {status}"><Icon name={icon} size={13} />{STATUS_LABEL[status]}</span>

<style>
	.badge {
		display: inline-flex;
		align-items: center;
		gap: 5px;
		padding: 2px 8px;
		border-radius: 999px;
		font-size: 12px;
		font-weight: 600;
		white-space: nowrap;
	}
	.ok {
		background: var(--good-soft);
		color: var(--good-ink);
	}
	.low {
		background: var(--warning-soft);
		color: var(--warning-ink);
	}
	.out {
		background: var(--critical-soft);
		color: var(--critical-ink);
	}
</style>
