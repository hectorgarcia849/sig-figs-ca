<script lang="ts">
	// The preview on a tracker's tile: a small chart, the riding map, a picture,
	// or, until one is chosen, a plain panel. Made at build time (see
	// server/previews.ts); chosen in lib/trackers.ts.
	import { barsPreview, linesPreview } from '#lib/charts/previews.ts';
	import Chart from '#lib/components/charts/Chart.svelte';
	import type { Preview } from '#lib/server/previews.ts';
	import { messages } from '#lib/text/messages.ts';

	let { preview }: { preview: Preview | null } = $props();
</script>

<div class="panel">
	{#if preview?.kind === 'lines'}
		<Chart
			chart={(width) => linesPreview(preview.years, preview.lines, width)}
			description={preview.description}
		/>
	{:else if preview?.kind === 'bars'}
		<Chart chart={(width) => barsPreview(preview.bars, width)} description={preview.description} />
	{:else if preview?.kind === 'map'}
		<svg
			class="map"
			viewBox={`0 0 ${preview.width} ${preview.height}`}
			role="img"
			aria-label={preview.description}
		>
			{#each preview.shapes as shape, index (index)}
				<path d={shape.d} fill={shape.colour} />
			{/each}
		</svg>
	{:else if preview?.kind === 'image'}
		<img src={preview.src} alt={preview.alt} loading="lazy" />
	{:else}
		<p class="none">{messages.previews.none}</p>
	{/if}
</div>

<style>
	.panel {
		display: flex;
		align-items: center;
		justify-content: center;
		aspect-ratio: 4 / 3;
		overflow: hidden;
		background: var(--color-surface);
		border-radius: var(--radius);
	}

	.panel > :global(*) {
		width: 100%;
	}

	.map {
		height: 100%;
		padding: var(--space-s);
	}

	.map path {
		stroke: var(--color-surface);
		stroke-width: 0.3;
	}

	img {
		height: 100%;
		object-fit: cover;
	}

	.none {
		margin: 0;
		font-size: 0.8125rem;
		text-align: center;
		color: var(--color-muted);
	}
</style>
