<script lang="ts">
	// A stacked area chart of a piece's frozen figures, with its key. In
	// Markdown, usually inside a <Scrolly>, whose steps change what it shows:
	//
	//     show="total"                  one band for the total
	//     highlight="Health, Defence"   these groups in colour, the rest grey
	//     marks="2008-09, 2024-25"      write the figures for these years
	import { modeColour } from '#lib/charts/draw.ts';
	import { stackedBands, stackedChart } from '#lib/charts/stacked.ts';
	import Chart from '#lib/components/charts/Chart.svelte';
	import { fiscalYearLabel } from '#lib/text/format.ts';
	import { messages } from '#lib/text/messages.ts';
	import { usePieceSources } from './context.ts';
	import { namesListed, readGroupedCsv, yearsListed } from './data.ts';
	import { FORMATS, type FormatName } from './formats.ts';

	let {
		data,
		title,
		show = 'groups',
		highlight = '',
		marks = '',
		format = 'dollars',
		source
	}: {
		data: string; // the CSV, imported with ?raw
		title: string; // what the chart shows, for its description
		show?: 'total' | 'groups';
		highlight?: string;
		marks?: string;
		format?: FormatName;
		source?: string; // a source's id; left out inside a <Scrolly>, which credits it
	} = $props();

	const text = messages.pieces;
	const sources = usePieceSources();
	const credit = $derived(source ? sources().find((each) => each.id === source) : undefined);
	const figures = $derived(readGroupedCsv(data));
	const view = $derived({ show, highlight: namesListed(highlight), marks: yearsListed(marks) });
	const bands = $derived(stackedBands(figures, view, { total: text.total, other: text.other }));
	const write = $derived(FORMATS[format]);

	const description = $derived.by(() => {
		const total = (index: number) => bands.reduce((sum, band) => sum + band.values[index], 0);
		const last = figures.years.length - 1;
		return text.stackedDescription(
			title,
			fiscalYearLabel(figures.years[0]),
			fiscalYearLabel(figures.years[last]),
			write(total(0)),
			write(total(last))
		);
	});
	// Top band first, as the bands are stacked on the chart.
	const key = $derived([...bands].reverse());
</script>

<Chart chart={(width) => stackedChart(figures, bands, view, write, width)} {description} />

<ul class="key" aria-label={text.chartKey}>
	{#each key as band (band.name)}
		<li><span class="swatch" style:background={modeColour(band.colour)}></span>{band.name}</li>
	{/each}
</ul>

{#if credit}
	<p class="source">
		{text.sourcePrefix}
		<!-- A link to the source's own site, not a page of this site. -->
		<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
		<a href={credit.url}>{credit.name}</a>
	</p>
{/if}

<style>
	.key {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-xs) var(--space-m);
		margin: var(--space-s) 0 0;
		padding: 0;
		list-style: none;
		font-size: 0.875rem;
		color: var(--color-soft);
	}

	.key li {
		display: inline-flex;
		align-items: center;
		gap: var(--space-xs);
	}

	.source {
		margin: var(--space-s) 0 0;
		font-size: 0.875rem;
		color: var(--color-muted);
	}

	.swatch {
		width: 0.75rem;
		height: 0.75rem;
		border-radius: 2px;
	}
</style>
