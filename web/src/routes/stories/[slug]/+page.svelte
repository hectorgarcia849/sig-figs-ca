<script lang="ts">
	// A story: its headline, summary and where its figures came from, then the
	// story itself (Markdown with charts), then its sources.
	import { setPieceSources } from '#lib/pieces/context.ts';
	import SourceList from '#lib/pieces/SourceList.svelte';
	import { formatDate } from '#lib/text/format.ts';
	import { messages as m } from '#lib/text/messages.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const story = $derived(data.story);
	setPieceSources(() => data.story.sources);
</script>

<svelte:head>
	<title>{story.title} | {m.siteName}</title>
	<meta name="description" content={story.summary} />
</svelte:head>

<article>
	<header>
		<p class="piece-label">{m.pieces.story} · {formatDate(story.date)}</p>
		<h1>{story.title}</h1>
		<p class="summary">{story.summary}</p>
		<p class="data-note">{story.dataNote}</p>
	</header>

	<div class="piece-prose">
		<data.Body />
	</div>

	<SourceList sources={story.sources} />
</article>

<style>
	header {
		max-width: 44rem;
		margin: var(--space-l) auto var(--space-xl);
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

	.data-note {
		max-width: 36rem;
		margin: var(--space-l) auto 0;
		padding-top: var(--space-m);
		border-top: 1px solid var(--color-rule);
		font-size: 0.875rem;
		color: var(--color-muted);
	}

	article :global(.sources) {
		max-width: 40rem;
		margin-left: auto;
		margin-right: auto;
	}
</style>
