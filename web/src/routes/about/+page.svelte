<script lang="ts">
	// About: what the site is, how the figures are made, then every source table.
	import Methodology from '#lib/content/Methodology.svelte';
	import { formatDate } from '#lib/text/format.ts';
	import { messages as m } from '#lib/text/messages.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<svelte:head>
	<title>{m.about.title} | {m.siteName}</title>
</svelte:head>

<h1>{m.about.title}</h1>

<div class="prose">
	{#each m.about.intro as paragraph (paragraph)}
		<p class="intro">{paragraph}</p>
	{/each}

	<Methodology />

	<section id="sources">
		<h2>{m.sourceTables}</h2>
		<ul>
			{#each data.sources as source (source.source_id)}
				<li>
					<!-- External links to Statistics Canada and Elections Canada, not pages of this site. -->
					<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
					<a href={source.url_en}
						>{source.table_number ? `${source.table_number}: ` : ''}{source.title_en}</a
					>
					({m.releasedOn(formatDate(source.release))},
					{#if source.doi}
						{m.doi}
						<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
						<a href={source.doi}>{source.doi}</a>)
					{:else}
						<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
						<a href={source.licence_url}>{m.termsOfUse}</a>)
					{/if}
				</li>
			{/each}
		</ul>
		<p>
			{m.licenceStatement}
			<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
			<a href={m.licenceUrl}>{m.licence}</a>.
		</p>
	</section>
</div>

<style>
	.prose {
		max-width: 48rem;
	}

	.intro {
		font-size: 1.125rem;
		color: var(--color-soft);
	}

	.prose :global(dt) {
		font-weight: 700;
		margin-top: var(--space-m);
	}

	.prose :global(dd) {
		margin-left: 0;
	}
</style>
