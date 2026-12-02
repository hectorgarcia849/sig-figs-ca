/**
 * What every chart is made of, in one shape that the chart, its table, its
 * notes and its CSV download all read from, so they always show the same
 * figures.
 *
 *     Line   one series drawn over the years (trend charts)
 *     Bar    one series at one year (ranking charts)
 */
import type { CsvValue } from './csv.ts';
import { fiscalYearLabel, formatChange, formatMeasure } from '#lib/text/format.ts';
import { messages } from '#lib/text/messages.ts';
import { isInflationAdjusted, type Measure } from '#lib/model/measures.ts';
import { changeBetween, changeFromYearBefore } from '#lib/model/totals.ts';
import type { MeasureSeries, RevisionStatus, Source } from '#lib/model/types.ts';

/** A series with the name it is shown under, e.g. "Health" or "Ontario". */
export interface Line {
	label: string;
	series: MeasureSeries;
	id?: string; // what the line stands for, e.g. function "707" or government "on"
	highlight?: boolean; // drawn in a different colour on ranking charts
}

/** One line's figure at one year. */
export interface Bar {
	label: string;
	value: number | null;
	revisionStatus: RevisionStatus;
	series: MeasureSeries;
	id?: string;
	highlight?: boolean; // drawn in a different colour, e.g. the province being viewed
}

/** One headline figure tile: what it is, the figure, and an optional line under it. */
export interface KeyFigure {
	label: string;
	value: string;
	mark?: string; // "p" or "r"
	detail?: string; // e.g. "+4.2% from 2023-24"
	href?: string; // makes the tile a link (already resolved)
}

/** A table: column names, then one row per item (its name, then its cells). */
export interface TableData {
	columns: string[];
	rows: { header: string; href?: string; cells: { text: string; mark?: string }[] }[];
}

/** Each line's figure at one year, largest first. Lines with no figure go last. */
export function barsAt(lines: Line[], yearIndex: number, measure: Measure): Bar[] {
	return lines
		.map((line) => ({
			label: line.label,
			value: line.series.values[measure][yearIndex],
			revisionStatus: line.series.revision_status[yearIndex],
			series: line.series,
			id: line.id,
			highlight: line.highlight
		}))
		.sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity));
}

/** "p" for preliminary, "r" for revised, nothing otherwise. */
export function revisionMark(status: RevisionStatus): string | undefined {
	const m = messages;
	if (status === 'preliminary') return m.preliminaryMark;
	if (status === 'revised') return m.revisedMark;
	return undefined;
}

// --- Headline figures -------------------------------------------------------

/**
 * Total, per person and share of GDP for one year, each with its change from
 * the year before. Totals and per-person figures are in inflation-adjusted
 * dollars when an inflation-adjusted measure is chosen.
 */
export function headlineFigures(
	total: MeasureSeries,
	years: number[],
	yearIndex: number,
	measure: Measure
): KeyFigure[] {
	const m = messages;
	const real = isInflationAdjusted(measure);
	const shown: [string, Measure][] = [
		[m.totalSpending, real ? 'amount_real' : 'amount'],
		[m.perPerson, real ? 'amount_real_per_person' : 'amount_per_person'],
		[m.shareOfGdp, 'percent_of_gdp']
	];
	return shown.map(([label, each]) => figureTile(label, total, each, years, yearIndex));
}

/** One tile: a series' figure for one year, and its change from the year before. */
export function figureTile(
	label: string,
	series: MeasureSeries,
	measure: Measure,
	years: number[],
	yearIndex: number
): KeyFigure {
	const value = series.values[measure][yearIndex];
	const change = changeFromYearBefore(series, measure, yearIndex);
	return {
		label,
		value: value === null ? messages.noFigure : formatMeasure(measure, value),
		mark: revisionMark(series.revision_status[yearIndex]),
		detail:
			change === null
				? undefined
				: messages.changeFrom(formatChange(measure, change), fiscalYearLabel(years[yearIndex - 1]))
	};
}

// --- Tables -----------------------------------------------------------------

/** A trend chart as a table: one row per year (newest first), one column per line. */
export function trendTable(lines: Line[], years: number[], measure: Measure): TableData {
	const m = messages;
	return {
		columns: [m.fiscalYear, ...lines.map((line) => line.label)],
		rows: years
			.map((year, index) => ({
				header: fiscalYearLabel(year),
				cells: lines.map((line) =>
					cell(line.series.values[measure][index], line.series.revision_status[index], measure)
				)
			}))
			.reverse()
	};
}

/** A ranking chart as a table: one row per bar, largest first. */
export function rankingTable(
	bars: Bar[],
	nameColumn: string,
	measure: Measure,
	linkFor?: (bar: Bar) => string | undefined // a page about each bar, e.g. the function's page
): TableData {
	return {
		columns: [nameColumn, messages.measures[measure]],
		rows: bars.map((bar) => ({
			header: bar.label,
			href: linkFor?.(bar),
			cells: [cell(bar.value, bar.revisionStatus, measure)]
		}))
	};
}

/**
 * Each line's figure in two years and the change between them, in the order
 * given (e.g. largest first): a percentage for money, percentage points for
 * share of GDP.
 */
export function changeTable(
	lines: Line[],
	years: number[],
	fromIndex: number,
	toIndex: number,
	nameColumn: string,
	measure: Measure
): TableData {
	const m = messages;
	const at = (line: Line, index: number) =>
		cell(line.series.values[measure][index], line.series.revision_status[index], measure);
	return {
		columns: [
			nameColumn,
			fiscalYearLabel(years[fromIndex]),
			fiscalYearLabel(years[toIndex]),
			m.comparePage.change
		],
		rows: lines.map((line) => {
			const change = changeBetween(line.series, measure, fromIndex, toIndex);
			return {
				header: line.label,
				cells: [
					at(line, fromIndex),
					at(line, toIndex),
					{ text: change === null ? m.noFigure : formatChange(measure, change) }
				]
			};
		})
	};
}

function cell(value: number | null, status: RevisionStatus, measure: Measure) {
	if (value === null) return { text: messages.noFigure };
	return { text: formatMeasure(measure, value), mark: revisionMark(status) };
}

// --- CSV downloads ----------------------------------------------------------

/**
 * Figures as CSV rows: one row per line and year, with the exact value (not
 * rounded for display), its revision status, and where it comes from.
 */
export function figuresCsv(
	lines: Line[],
	years: number[],
	nameColumn: string,
	measure: Measure,
	sources: Source[]
): CsvValue[][] {
	const m = messages;
	const tableNumber = new Map(sources.map((source) => [source.source_id, source.table_number]));
	const header = [
		m.fiscalYear,
		nameColumn,
		m.measures[measure],
		m.revisionStatus,
		m.sourceTable,
		m.vector
	];
	const rows = lines.flatMap((line) =>
		years.map((year, index) => [
			fiscalYearLabel(year),
			line.label,
			line.series.values[measure][index],
			line.series.revision_status[index],
			tableNumber.get(line.series.source_id) ?? line.series.source_id,
			line.series.vector
		])
	);
	return [header, ...rows];
}

// --- Notes and sources ------------------------------------------------------

/**
 * The notes a chart needs for the figures it shows: which dollars real
 * figures are in, and where share of GDP rests on part-year GDP.
 */
export function measureNotes(
	lines: Line[],
	years: number[],
	shownYearIndexes: number[],
	measure: Measure,
	baseYear: number
): string[] {
	const m = messages;
	const notes: string[] = [];
	if (isInflationAdjusted(measure)) {
		notes.push(m.inBaseYearDollars(fiscalYearLabel(baseYear)));
	}
	if (measure === 'percent_of_gdp') {
		const partial = shownYearIndexes.filter((index) =>
			lines.some((line) => line.series.gdp_method[index] === 'partial')
		);
		for (const index of partial) {
			notes.push(m.partialGdp(fiscalYearLabel(years[index])));
		}
	}
	return notes;
}

/** The sources behind some series, each listed once. */
export function sourcesOf(series: MeasureSeries[], sources: Source[]): Source[] {
	const used = new Set(series.map((each) => each.source_id));
	return sources.filter((source) => used.has(source.source_id));
}
