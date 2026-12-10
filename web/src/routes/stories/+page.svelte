<script lang="ts">
	// Every story, newest first, each as a row with its picture.
	import PieceRow from '#lib/components/listings/PieceRow.svelte';
	import { messages as m } from '#lib/text/messages.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<svelte:head>
	<title>{m.nav.stories} | {m.siteName}</title>
	<meta name="description" content={m.listings.storiesIntro} />
</svelte:head>

<h1>{m.nav.stories}</h1>
<p class="listing-intro">{m.listings.storiesIntro}</p>

{#each data.stories as story (story.slug)}
	<PieceRow piece={story} />
{/each}
