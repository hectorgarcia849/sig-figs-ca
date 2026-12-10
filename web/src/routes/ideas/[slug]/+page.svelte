<script lang="ts">
	// An idea: its headline and summary, its photograph (the one on the home
	// page), then the essay itself (Markdown with more photographs), then its
	// sources, if it lists any.
	import { setPieceSources } from '#lib/pieces/context.ts';
	import Photo from '#lib/pieces/Photo.svelte';
	import SourceList from '#lib/pieces/SourceList.svelte';
	import { formatDate } from '#lib/text/format.ts';
	import { messages as m } from '#lib/text/messages.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const idea = $derived(data.idea);
	setPieceSources(() => data.idea.sources);
</script>

<svelte:head>
	<title>{idea.title} | {m.siteName}</title>
	<meta name="description" content={idea.summary} />
</svelte:head>

<article>
	<header>
		<p class="piece-label">{m.pieces.idea} · {formatDate(idea.date)}</p>
		<h1>{idea.title}</h1>
		<p class="summary">{idea.summary}</p>
	</header>

	<div class="lead-photo">
		<Photo
			src={idea.picture.src}
			alt={idea.picture.alt}
			credit={idea.picture.credit}
			licence={idea.picture.licence}
			loading="eager"
		/>
	</div>

	<div class="piece-prose">
		<data.Body />
	</div>

	{#if idea.sources.length > 0}
		<SourceList sources={idea.sources} />
	{/if}
</article>

<style>
	header {
		max-width: 44rem;
		margin: var(--space-l) auto var(--space-l);
		text-align: center;
	}

	h1 {
		margin: var(--space-m) 0;
		font-size: clamp(2.25rem, 5.5vw, 3.75rem);
		font-weight: 400;
		line-height: 1.08;
	}

	.summary {
		font-family: var(--font-serif);
		font-size: 1.3125rem;
		line-height: 1.5;
		color: var(--color-soft);
	}

	/* Wider than the text, like the charts in a story. */
	.lead-photo {
		max-width: 60rem;
		margin: 0 auto var(--space-xl);
	}

	article :global(.sources) {
		max-width: 40rem;
		margin-left: auto;
		margin-right: auto;
	}
</style>
