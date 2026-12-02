<script lang="ts">
	// Privacy: what the site does (and does not do) with visitors' information.
	import Privacy from '#lib/content/Privacy.svelte';
	import { messages as m } from '#lib/text/messages.ts';
</script>

<svelte:head>
	<title>{m.privacy} | {m.siteName}</title>
</svelte:head>

<h1>{m.privacy}</h1>

<div class="prose">
	<Privacy />
</div>

<style>
	.prose {
		max-width: 48rem;
	}
</style>
