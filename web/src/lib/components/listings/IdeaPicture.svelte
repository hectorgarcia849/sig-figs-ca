<script lang="ts">
	// An idea's picture on the home and listing pages: its photograph, cropped
	// to the same shape on every row, with who took it under what licence.
	import type { Idea } from '#lib/server/pieces.ts';
	import { messages } from '#lib/text/messages.ts';

	let { picture }: { picture: Idea['picture'] } = $props();
</script>

<figure class="picture">
	<img src={picture.src} alt={picture.alt} loading="lazy" />
	<figcaption>{messages.pieces.photoCredit(picture.credit, picture.licence)}</figcaption>
</figure>

<style>
	figure {
		margin: 0;
	}

	img {
		display: block;
		width: 100%;
		aspect-ratio: 3 / 2;
		object-fit: cover;
		border-radius: var(--radius);
	}

	figcaption {
		margin-top: var(--space-xs);
		font-size: 0.8125rem;
		color: var(--color-muted);
	}
</style>
