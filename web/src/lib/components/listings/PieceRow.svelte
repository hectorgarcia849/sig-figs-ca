<script lang="ts">
	// One story or idea as a row: its label, headline and summary on the left,
	// its picture on the right (beneath, on narrow screens): a story's chart, an
	// idea's photograph. The whole row opens the piece, though only the headline
	// is the link, so screen readers hear a short link name.
	import { resolve } from '$app/paths';
	import type { Idea, Story } from '#lib/server/pieces.ts';
	import { formatDate } from '#lib/text/format.ts';
	import { messages } from '#lib/text/messages.ts';
	import IdeaPicture from './IdeaPicture.svelte';
	import StoryPicture from './StoryPicture.svelte';

	let {
		piece,
		lead = false,
		level = 2
	}: {
		piece: Story | Idea;
		lead?: boolean; // the first row on the home page: a larger headline
		level?: 2 | 3; // the headline's heading level on this page
	} = $props();

	const label = $derived(piece.type === 'stories' ? messages.pieces.story : messages.pieces.idea);
	const address = $derived(
		piece.type === 'stories'
			? resolve('/stories/[slug]', { slug: piece.slug })
			: resolve('/ideas/[slug]', { slug: piece.slug })
	);
</script>

<article class="row" class:lead>
	<div class="words">
		<p class="piece-label">{label} · {formatDate(piece.date)}</p>
		<svelte:element this={`h${level}`} class="headline">
			<a href={address}>{piece.title}</a>
		</svelte:element>
		<p class="summary">{piece.summary}</p>
	</div>
	{#if piece.type === 'stories'}
		<StoryPicture picture={piece.picture} />
	{:else}
		<IdeaPicture picture={piece.picture} />
	{/if}
</article>

<style>
	.row {
		position: relative;
		display: grid;
		grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
		gap: var(--space-l);
		padding: var(--space-l) 0 var(--space-xl);
		border-top: 1px solid var(--color-rule);
	}

	.row.lead {
		border-top-color: transparent;
		padding-top: var(--space-m);
	}

	.words {
		display: flex;
		flex-direction: column;
		gap: var(--space-s);
	}

	.headline {
		margin: 0;
		font-size: 1.75rem;
		line-height: 1.15;
	}

	.lead .headline {
		font-size: clamp(1.875rem, 3.5vw, 2.25rem);
	}

	.headline a {
		color: var(--color-text);
		text-decoration: none;
	}

	/* The headline's link covers the whole row. */
	.headline a::after {
		content: '';
		position: absolute;
		inset: 0;
	}

	.row:hover .headline a,
	.headline a:focus-visible {
		text-decoration: underline;
		text-decoration-thickness: 1px;
		text-underline-offset: 0.2em;
	}

	.summary {
		margin: 0;
		font-size: 1.0625rem;
		line-height: 1.5;
		color: var(--color-muted);
	}

	@media (max-width: 48rem) {
		.row {
			grid-template-columns: minmax(0, 1fr);
			gap: var(--space-m);
		}
	}
</style>
