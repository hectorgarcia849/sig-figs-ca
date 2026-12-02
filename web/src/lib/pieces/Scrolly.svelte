<script lang="ts">
	// A scrolling chart: the chart stays in view while the reader scrolls
	// through its <Step>s, and changes to match the step being read. After
	// the steps come the chart's table, its source and a CSV download.
	//
	//     <Scrolly chart={StackedArea} data={spending} title="..." source="statcan-10-10-0005">
	//     <Step show="total" marks="2008-09, 2024-25">
	//
	//     In 2008–09, ...
	//
	//     </Step>
	//     </Scrolly>
	//
	// Without JavaScript every step is still there to read, with the chart as
	// the first step shows it.
	import type { Component, Snippet } from 'svelte';
	import { downloadCsv } from '#lib/charts/csv.ts';
	import DataTable from '#lib/components/charts/DataTable.svelte';
	import { messages } from '#lib/text/messages.ts';
	import { usePieceSources } from './context.ts';
	import { groupedTable, readGroupedCsv } from './data.ts';
	import { FORMATS, type FormatName } from './formats.ts';
	import { provideSteps, type StepSettings } from './scrolly.ts';

	let {
		chart: ChartPart,
		data,
		title,
		source,
		format = 'dollars',
		children
	}: {
		// eslint-disable-next-line @typescript-eslint/no-explicit-any -- each chart takes its own settings
		chart: Component<any>;
		data: string; // the CSV, imported with ?raw
		title: string; // shown above the chart
		source: string; // the id of one of the piece's sources
		format?: FormatName;
		children: Snippet; // the steps
	} = $props();

	// The part of the screen where a step counts as being read: a band across the middle.
	const READING_BAND = '-45% 0px -45% 0px';

	const m = messages;
	const headingId = $props.id();
	const sources = usePieceSources();
	const credit = $derived(sources().find((each) => each.id === source));
	const figures = $derived(readGroupedCsv(data));
	const fileName = $derived(
		`${title
			.toLowerCase()
			.replace(/[^a-z0-9]+/g, '-')
			.replace(/^-|-$/g, '')}.csv`
	);

	// Filled in by the steps as they are drawn (before the chart, which comes after them).
	const steps: StepSettings[] = [];
	let active = $state(0);
	provideSteps({
		register: (settings) => steps.push(settings) - 1,
		active: () => active
	});

	let stepList = $state<HTMLElement>();
	$effect(() => {
		if (!stepList) return;
		const observer = new IntersectionObserver(
			(entries) => {
				for (const entry of entries) {
					if (entry.isIntersecting) active = Number((entry.target as HTMLElement).dataset.step);
				}
			},
			{ rootMargin: READING_BAND }
		);
		for (const step of stepList.querySelectorAll('[data-step]')) observer.observe(step);
		return () => observer.disconnect();
	});
</script>

<div class="scrolly">
	<div class="steps" bind:this={stepList}>
		{@render children()}
	</div>
	<figure class="graphic" aria-labelledby={headingId}>
		<p class="graphic-title" id={headingId}>{title}</p>
		<ChartPart {data} {title} {format} {...steps[active]} />
	</figure>
</div>

<div class="after">
	<details>
		<summary>{m.viewAsTable}</summary>
		<DataTable table={groupedTable(figures, FORMATS[format])} caption={title} />
	</details>
	{#if credit}
		<p class="source">
			{m.pieces.sourcePrefix}
			<!-- A link to the source's own site, not a page of this site. -->
			<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
			<a href={credit.url}>{credit.name}</a>
		</p>
	{/if}
	<button type="button" onclick={() => downloadCsv(fileName, [figures.header, ...figures.rows])}>
		{m.downloadCsv}
	</button>
</div>

<style>
	.scrolly {
		display: grid;
		grid-template-columns: minmax(16rem, 2fr) minmax(0, 3fr);
		gap: var(--space-l);
		margin: var(--space-xl) 0 0;
	}

	.steps {
		padding-top: 20vh;
	}

	.graphic {
		position: sticky;
		top: var(--space-m);
		align-self: start;
		margin: 0;
		padding: var(--space-m);
		background: var(--color-surface);
		border-radius: var(--radius);
	}

	.graphic-title {
		margin: 0 0 var(--space-s);
		font-size: 0.875rem;
		color: var(--color-muted);
	}

	/* On narrow screens the chart sits at the top and the steps scroll over it. */
	@media (max-width: 48rem) {
		.scrolly {
			grid-template-columns: minmax(0, 1fr);
		}

		.graphic {
			order: -1;
			top: 0;
			z-index: 0;
		}

		.steps {
			padding-top: 40vh;
		}
	}

	.after {
		margin-bottom: var(--space-xl);
		color: var(--color-muted);
		font-size: 0.875rem;
	}

	summary {
		cursor: pointer;
		color: var(--color-accent);
	}

	.source {
		margin: var(--space-s) 0;
	}

	button {
		padding: var(--space-xs) var(--space-s);
		border: 1px solid var(--color-border);
		border-radius: var(--radius);
		background: var(--color-surface);
		cursor: pointer;
	}
</style>
