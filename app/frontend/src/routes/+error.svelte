<script lang="ts">
	import { page } from '$app/state';
</script>

<div class="wrap">
	<div class="card">
		<h1>{page.status}</h1>
		<p class="muted">{page.error?.message ?? 'Something went wrong.'}</p>
		<a class="btn primary" href="/">Back to dashboard</a>
	</div>
</div>

<style>
	.wrap {
		min-height: 100vh;
		display: grid;
		place-items: center;
		padding: 24px;
	}
	.card {
		text-align: center;
		padding: 32px 40px;
	}
	p {
		margin: 8px 0 20px;
	}
</style>
