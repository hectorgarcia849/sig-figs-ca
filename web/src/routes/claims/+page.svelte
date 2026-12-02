<script lang="ts">
	// Every claim, newest first: the claim, its verdict and short answer.
	import ClaimEntry from '#lib/components/listings/ClaimEntry.svelte';
	import { messages as m } from '#lib/text/messages.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<svelte:head>
	<title>{m.nav.claims} | {m.siteName}</title>
	<meta name="description" content={m.listings.claimsIntro} />
</svelte:head>

<h1>{m.nav.claims}</h1>
<p class="listing-intro">{m.listings.claimsIntro}</p>

<div class="claims">
	{#each data.claims as claim (claim.slug)}
		<ClaimEntry {claim} />
	{/each}
</div>

<style>
	.claims {
		max-width: 44rem;
	}
</style>
