<script lang="ts">
	// One claim, short: the claim as paraphrased, then the verdict and the
	// short answer. The claim opens its own page, which can say more.
	import { resolve } from '$app/paths';
	import { verdictLabel } from '#lib/pieces/verdicts.ts';
	import type { Claim } from '#lib/server/pieces.ts';
	import { formatDate } from '#lib/text/format.ts';
	import { messages } from '#lib/text/messages.ts';

	let {
		claim,
		lead = false,
		level = 2
	}: {
		claim: Claim;
		lead?: boolean; // the first claim on the home page: larger, with no rule above
		level?: 2 | 3; // the claim's heading level on this page
	} = $props();
</script>

<article class="claim" class:lead>
	<p class="label">{messages.pieces.claim} · {formatDate(claim.date)}</p>
	<svelte:element this={`h${level}`} class="said">
		<a href={resolve('/claims/[slug]', { slug: claim.slug })}>{claim.claim}</a>
	</svelte:element>
	<p class="answer"><strong>{verdictLabel(claim.verdict)}.</strong> {claim.short}</p>
</article>

<style>
	.claim {
		position: relative;
		display: flex;
		flex-direction: column;
		gap: var(--space-s);
		padding: var(--space-m) 0 var(--space-l);
		border-top: 1px solid var(--color-rule);
	}

	.claim.lead {
		border-top-color: transparent;
	}

	.label {
		margin: 0;
		font-size: 0.75rem;
		font-weight: 700;
		letter-spacing: 0.1em;
		text-transform: uppercase;
		color: var(--color-muted);
	}

	.said {
		margin: 0;
		font-size: 1.25rem;
		font-style: italic;
		font-weight: 400;
		line-height: 1.25;
	}

	.lead .said {
		font-size: 1.5rem;
	}

	.said a {
		color: var(--color-text);
		text-decoration: none;
	}

	/* The claim's link covers the whole entry. */
	.said a::after {
		content: '';
		position: absolute;
		inset: 0;
	}

	.claim:hover .said a,
	.said a:focus-visible {
		text-decoration: underline;
		text-decoration-thickness: 1px;
		text-underline-offset: 0.2em;
	}

	.answer {
		margin: 0;
		font-size: 0.9375rem;
		line-height: 1.5;
		color: var(--color-soft);
	}

	.answer strong {
		color: var(--color-text);
	}
</style>
