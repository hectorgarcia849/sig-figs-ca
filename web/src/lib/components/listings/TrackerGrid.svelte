<script lang="ts">
	// The trackers as tiles: a preview of each, how often it is updated, its
	// name and what it shows. Each tile opens its tracker.
	import { resolve } from '$app/paths';
	import type { Preview } from '#lib/server/previews.ts';
	import { TRACKERS } from '#lib/trackers.ts';
	import TrackerPreview from './TrackerPreview.svelte';

	let {
		previews,
		level = 2
	}: {
		previews: Record<string, Preview | null>; // by tracker address
		level?: 2 | 3; // the names' heading level on this page
	} = $props();
</script>

<ul class="grid">
	{#each TRACKERS as tracker (tracker.address)}
		<li class="tile">
			<TrackerPreview preview={previews[tracker.address] ?? null} />
			<p class="updated">{tracker.text.updated}</p>
			<svelte:element this={`h${level}`} class="name">
				<a href={resolve(tracker.address)}>{tracker.text.name}</a>
			</svelte:element>
			<p class="about">{tracker.text.about}</p>
		</li>
	{/each}
</ul>

<style>
	.grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(13rem, 1fr));
		gap: var(--space-l) var(--space-l);
		margin: 0;
		padding: 0;
		list-style: none;
	}

	.tile {
		position: relative;
		display: flex;
		flex-direction: column;
		gap: var(--space-s);
	}

	.updated {
		margin: 0;
		font-size: 0.75rem;
		color: var(--color-muted);
	}

	.name {
		margin: 0;
		font-size: 1.25rem;
		line-height: 1.2;
	}

	.name a {
		color: var(--color-text);
		text-decoration: none;
	}

	/* The name's link covers the whole tile. */
	.name a::after {
		content: '';
		position: absolute;
		inset: 0;
	}

	.tile:hover .name a,
	.name a:focus-visible {
		text-decoration: underline;
		text-decoration-thickness: 1px;
		text-underline-offset: 0.2em;
	}

	.about {
		margin: 0;
		font-size: 0.9375rem;
		line-height: 1.5;
		color: var(--color-soft);
	}
</style>
