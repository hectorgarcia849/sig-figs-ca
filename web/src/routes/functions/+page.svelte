<script lang="ts">
	// The functions list: the 10 functions of government, with what all
	// governments spent on each in the latest year.
	import { resolve } from '$app/paths';
	import DataTable from '#lib/components/charts/DataTable.svelte';
	import { revisionMark, type TableData } from '#lib/charts/figures.ts';
	import { fiscalYearLabel, formatMeasure } from '#lib/text/format.ts';
	import { messages } from '#lib/text/messages.ts';
	import { functionName } from '#lib/model/names.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const m = messages;
	const table = $derived<TableData>({
		columns: [m.function, m.totalSpending, m.perPerson, m.shareOfGdp],
		rows: data.functions
			.filter((each) => each.level === 1)
			.map((each) => {
				const figures = data.figures.find((figure) => figure.id === each.function_id);
				const mark = figures ? revisionMark(figures.revisionStatus) : undefined;
				return {
					header: functionName(data.functions, each.function_id),
					href: resolve('/functions/[id]', { id: each.function_id }),
					cells: figures
						? [
								{ text: formatMeasure('amount', figures.amount), mark },
								{ text: formatMeasure('amount_per_person', figures.perPerson), mark },
								{ text: formatMeasure('percent_of_gdp', figures.percentOfGdp), mark }
							]
						: [{ text: m.noFigure }, { text: m.noFigure }, { text: m.noFigure }]
				};
			})
	});
</script>

<svelte:head>
	<title>{m.functionsTitle} | {m.siteName}</title>
</svelte:head>

<h1>{m.functionsTitle}</h1>
<p class="intro">{m.functionsIntro}</p>

<DataTable {table} caption={`${m.allGovernments}, ${fiscalYearLabel(data.latestYear)}`} />

<style>
	.intro {
		max-width: 48rem;
	}
</style>
