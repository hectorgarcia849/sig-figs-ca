<script lang="ts">
	// Every tracker: the live pages, updated as new figures are released.
	import TrackerGrid from '#lib/components/listings/TrackerGrid.svelte';
	import { messages as m } from '#lib/text/messages.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<svelte:head>
	<title>{m.nav.trackers} | {m.siteName}</title>
	<meta name="description" content={m.listings.trackersIntro} />
</svelte:head>

<h1>{m.nav.trackers}</h1>
<p class="listing-intro">{m.listings.trackersIntro}</p>

<TrackerGrid previews={data.previews} />
