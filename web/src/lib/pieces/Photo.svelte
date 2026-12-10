<script lang="ts">
	// A photograph in a piece, always with words for readers who cannot see it,
	// and who took it under what licence (the build checks all three are there).
	//
	// In the Markdown's script: import harbour from './images/harbour.jpg';
	// then: <Photo src={harbour} alt="..." credit="..." licence="CC BY 4.0" caption="..." />
	import { messages } from '#lib/text/messages.ts';

	let {
		src,
		alt,
		credit,
		licence,
		caption = '',
		loading = 'lazy'
	}: {
		src: string; // the image, imported from the piece's images/ folder
		alt: string;
		credit: string;
		licence: string;
		caption?: string;
		// 'eager' for a photograph at the top of a page, shown at once.
		loading?: 'lazy' | 'eager';
	} = $props();
</script>

<figure>
	<img {src} {alt} {loading} />
	<figcaption>
		{#if caption}<span>{caption}</span>{/if}
		<span class="credit">{messages.pieces.photoCredit(credit, licence)}</span>
	</figcaption>
</figure>

<style>
	figure {
		margin: var(--space-l) 0;
	}

	img {
		display: block;
		width: 100%;
		height: auto;
		border-radius: var(--radius);
	}

	figcaption {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		gap: var(--space-xs) var(--space-m);
		margin-top: var(--space-s);
		font-size: 0.875rem;
		color: var(--color-muted);
	}
</style>
