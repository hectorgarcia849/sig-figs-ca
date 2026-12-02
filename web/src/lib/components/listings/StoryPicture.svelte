<script lang="ts">
	// A story's picture on the home and listing pages: its stacked chart, small
	// and without figures, with the first and last years and a key beneath.
	import { modeColour } from '#lib/charts/draw.ts';
	import { stackedBands, stackedPicture } from '#lib/charts/stacked.ts';
	import Chart from '#lib/components/charts/Chart.svelte';
	import { readGroupedCsv } from '#lib/pieces/data.ts';
	import { fiscalYearLabel } from '#lib/text/format.ts';
	import { messages } from '#lib/text/messages.ts';

	let { picture }: { picture: { csv: string; alt: string } } = $props();

	const text = messages.pieces;
	const figures = $derived(readGroupedCsv(picture.csv));
	const bands = $derived(
		stackedBands(
			figures,
			{ show: 'groups', highlight: [], marks: [] },
			{ total: text.total, other: text.other }
		)
	);
	// Top band first, as the bands are stacked in the picture.
	const key = $derived([...bands].reverse());
</script>

<div class="picture">
	<Chart chart={(width) => stackedPicture(figures, bands, width)} description={picture.alt} />
	<p class="years" aria-hidden="true">
		<span>{fiscalYearLabel(figures.years[0])}</span>
		<span>{fiscalYearLabel(figures.years.at(-1)!)}</span>
	</p>
	<ul class="key" aria-label={text.chartKey}>
		{#each key as band (band.name)}
			<li><span class="swatch" style:background={modeColour(band.colour)}></span>{band.name}</li>
		{/each}
	</ul>
</div>

<style>
	.years {
		display: flex;
		justify-content: space-between;
		margin: var(--space-xs) 0 0;
		font-size: 0.8125rem;
		color: var(--color-muted);
	}

	.key {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-xs) var(--space-m);
		margin: var(--space-s) 0 0;
		padding: 0;
		list-style: none;
		font-size: 0.8125rem;
		color: var(--color-soft);
	}

	.key li {
		display: inline-flex;
		align-items: center;
		gap: var(--space-xs);
	}

	.swatch {
		width: 0.625rem;
		height: 0.625rem;
		border-radius: 2px;
	}
</style>
