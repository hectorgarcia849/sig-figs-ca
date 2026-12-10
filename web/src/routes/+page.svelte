<script lang="ts">
	// Home: stories and ideas as rows, newest first, with the claims down the right, then
	// the trackers as a band across the page. The title and subtitle are in the
	// masthead (see +layout.svelte).
	import { resolve } from '$app/paths';
	import ClaimEntry from '#lib/components/listings/ClaimEntry.svelte';
	import PieceRow from '#lib/components/listings/PieceRow.svelte';
	import TrackerGrid from '#lib/components/listings/TrackerGrid.svelte';
	import { messages as m } from '#lib/text/messages.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<svelte:head>
	<title>{m.siteName}: {m.tagline.title}</title>
	<meta name="description" content={m.tagline.subtitle} />
</svelte:head>

<div class="front">
	<section class="stories" aria-labelledby="stories-heading">
		<h2 id="stories-heading" class="visually-hidden">{m.listings.storiesAndIdeas}</h2>
		{#each data.rows as piece, index (piece.address)}
			<PieceRow {piece} lead={index === 0} level={3} />
		{/each}
	</section>

	<aside class="rail" aria-labelledby="claims-heading">
		<h2 id="claims-heading" class="section-head">
			<a href={resolve('/claims')}>{m.listings.sectionLink(m.nav.claims)}</a>
		</h2>
		<p class="section-note">{m.listings.claimsNote}</p>
		{#each data.claims as claim, index (claim.slug)}
			<ClaimEntry {claim} lead={index === 0} level={3} />
		{/each}
	</aside>
</div>

<section class="trackers" aria-labelledby="trackers-heading">
	<div class="band-head">
		<h2 id="trackers-heading" class="section-head">
			<a href={resolve('/trackers')}>{m.listings.sectionLink(m.nav.trackers)}</a>
		</h2>
		<p class="section-note">{m.listings.trackersNote}</p>
	</div>
	<TrackerGrid previews={data.previews} level={3} />
</section>

<style>
	.front {
		display: grid;
		grid-template-columns: minmax(0, 3fr) minmax(16rem, 1fr);
		gap: var(--space-l);
		align-items: start;
	}

	.rail {
		padding-left: var(--space-l);
		border-left: 1px solid var(--color-rule);
	}

	.section-head {
		margin: var(--space-m) 0 var(--space-xs);
		font-family: var(--font-sans);
		font-size: 1.0625rem;
		font-weight: 700;
	}

	.section-head a {
		color: var(--color-text);
		text-decoration: underline;
		text-decoration-color: var(--color-accent);
		text-decoration-thickness: 2px;
		text-underline-offset: 0.35em;
	}

	.section-note {
		margin: 0 0 var(--space-s);
		font-size: 0.8125rem;
		line-height: 1.5;
		color: var(--color-muted);
	}

	.trackers {
		margin-top: var(--space-xl);
		padding-top: var(--space-s);
		border-top: 1px solid var(--color-text);
	}

	.band-head {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		justify-content: space-between;
		gap: 0 var(--space-l);
		margin-bottom: var(--space-m);
	}

	.band-head .section-note {
		margin: 0;
	}

	/* On narrow screens the claims follow the stories. */
	@media (max-width: 60rem) {
		.front {
			grid-template-columns: minmax(0, 1fr);
		}

		.rail {
			padding-left: 0;
			border-left: none;
			border-top: 1px solid var(--color-rule);
		}
	}
</style>
