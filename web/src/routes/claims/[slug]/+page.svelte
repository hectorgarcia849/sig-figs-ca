<script lang="ts">
	// A claim: the claim (in our own words), the verdict and short answer, then
	// the full response and its sources.
	import { setPieceSources } from '#lib/pieces/context.ts';
	import SourceList from '#lib/pieces/SourceList.svelte';
	import { verdictLabel } from '#lib/pieces/verdicts.ts';
	import { formatDate } from '#lib/text/format.ts';
	import { messages as m } from '#lib/text/messages.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const claim = $derived(data.claim);
	setPieceSources(() => data.claim.sources);
</script>

<svelte:head>
	<title>{claim.claim} | {m.siteName}</title>
	<meta name="description" content={`${verdictLabel(claim.verdict)}. ${claim.short}`} />
</svelte:head>

<article>
	<header>
		<p class="piece-label">{m.pieces.claim} · {formatDate(claim.date)}</p>
		<h1>{claim.claim}</h1>
		<p class="seen">{m.pieces.seen(claim.seen)}</p>
		<p class="answer">
			<strong>{verdictLabel(claim.verdict)}.</strong>
			{claim.short}
		</p>
	</header>

	<div class="piece-prose">
		<data.Body />
	</div>

	<SourceList sources={claim.sources} />
</article>

<style>
	article {
		max-width: 40rem;
		margin: var(--space-l) auto;
	}

	h1 {
		margin: var(--space-m) 0 var(--space-s);
		font-style: italic;
		font-weight: 400;
		font-size: clamp(1.75rem, 4vw, 2.5rem);
	}

	.seen {
		margin: 0;
		font-size: 0.875rem;
		color: var(--color-muted);
	}

	.answer {
		margin: var(--space-l) 0;
		padding: var(--space-m) 0;
		border-top: 1px solid var(--color-rule);
		border-bottom: 1px solid var(--color-rule);
		font-size: 1.125rem;
	}
</style>
