<script lang="ts">
	// The sources listed in a piece's header, at the end of the piece.
	import { messages } from '#lib/text/messages.ts';
	import type { PieceSource } from './checks.ts';

	let { sources }: { sources: PieceSource[] } = $props();
</script>

<section class="sources">
	<h2>{messages.pieces.sources}</h2>
	<ul>
		{#each sources as source (source.id)}
			<!-- Links to each source's own site, not pages of this site. -->
			<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
			<li><a href={source.url}>{source.name}</a></li>
		{/each}
	</ul>
</section>

<style>
	.sources {
		margin-top: var(--space-xl);
		padding-top: var(--space-m);
		border-top: 1px solid var(--color-rule);
		color: var(--color-soft);
		font-size: 0.9375rem;
	}

	h2 {
		font-family: var(--font-sans);
		font-size: 0.75rem;
		letter-spacing: 0.12em;
		text-transform: uppercase;
	}

	ul {
		padding-left: 1.25rem;
	}

	li + li {
		margin-top: var(--space-s);
	}
</style>
