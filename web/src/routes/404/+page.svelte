<script lang="ts">
	// "Page not found", for any address that has no page.
	import { resolve } from '$app/paths';
	import { messages as m } from '#lib/text/messages.ts';
</script>

<svelte:head>
	<title>{m.notFound.title} | {m.siteName}</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<h1>{m.notFound.title}</h1>
<p>{m.notFound.text}</p>
<a href={resolve('/')}>{m.notFound.home}</a>
