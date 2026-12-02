<script lang="ts">
	// The line above a tracker page's title: the way back up ("Trackers ›
	// Governments" on Ontario's page), then how often the tracker is updated
	// and, for Statistics Canada figures, the date they were built.
	import { resolve } from '$app/paths';
	import { formatDate } from '#lib/text/format.ts';
	import { messages as m } from '#lib/text/messages.ts';
	import { trackerOf } from '#lib/trackers.ts';

	let { pathname, builtAt }: { pathname: string; builtAt: string } = $props();

	const tracker = $derived(trackerOf(pathname));
	// On a tracker's own page the trail stops at "Trackers"; below it, it names the tracker too.
	const onSubPage = $derived(tracker !== undefined && pathname !== tracker.address);
	// e.g. "Updated with each Statistics Canada release · Data built November 24, 2026".
	const freshness = $derived(
		tracker?.showsDataDate
			? `${tracker.text.updated} · ${m.dataBuilt} ${formatDate(builtAt)}`
			: tracker?.text.updated
	);
</script>

{#if tracker}
	<div class="trail">
		<nav aria-label={m.trackerTrail}>
			<ol>
				<li><a href={resolve('/trackers')}>{m.nav.trackers}</a></li>
				{#if onSubPage}
					<li><a href={resolve(tracker.address)}>{tracker.text.name}</a></li>
				{/if}
			</ol>
		</nav>
		<p class="updated">{freshness}</p>
	</div>
{/if}

<style>
	.trail {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		gap: var(--space-xs) var(--space-m);
		margin-top: var(--space-m);
	}

	ol {
		display: flex;
		flex-wrap: wrap;
		margin: 0;
		padding: 0;
		list-style: none;
		font-size: 0.75rem;
		font-weight: 700;
		letter-spacing: 0.12em;
		text-transform: uppercase;
	}

	li + li::before {
		content: '›';
		margin: 0 var(--space-s);
		color: var(--color-muted);
	}

	a {
		color: var(--color-accent);
		text-decoration: none;
	}

	a:hover,
	a:focus-visible {
		text-decoration: underline;
	}

	.updated {
		margin: 0;
		font-size: 0.8125rem;
		color: var(--color-muted);
	}
</style>
