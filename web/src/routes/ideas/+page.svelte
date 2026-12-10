<script lang="ts">
	// Every idea, newest first, each as a row with its photograph. (Before the
	// first idea is written, the page is built but nothing links to it.)
	import PieceRow from '#lib/components/listings/PieceRow.svelte';
	import { messages as m } from '#lib/text/messages.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<svelte:head>
	<title>{m.nav.ideas} | {m.siteName}</title>
	<meta name="description" content={m.listings.ideasIntro} />
</svelte:head>

<h1>{m.nav.ideas}</h1>
<p class="listing-intro">{m.listings.ideasIntro}</p>

{#each data.ideas as idea (idea.slug)}
	<PieceRow piece={idea} />
{:else}
	<p>{m.listings.noIdeas}</p>
{/each}
