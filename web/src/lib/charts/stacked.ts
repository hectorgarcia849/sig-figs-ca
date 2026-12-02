/**
 * Stacked area charts: groups stacked over the fiscal years, so the top edge
 * is the total.
 *
 * The largest groups get the series colours, always the same colour for the
 * same group; the rest are added together as one grey band. A chart can
 * instead show only the total, or keep a few groups in colour and turn the
 * others grey, and write the figures for chosen years on the chart.
 */
import * as Plot from '@observablehq/plot';
import type { GroupedFigures } from '#lib/pieces/data.ts';
import { fiscalYearLabel } from '#lib/text/format.ts';
import { CHART_GREY, CHART_WIDTH, HIGHLIGHT_COLOUR, LINE_COLOURS, PAGE_COLOUR } from './draw.ts';

const HEIGHT = 360;
const MARGIN_LEFT = 64; // room for labels such as "$30,000"
const MARGIN_RIGHT = 32; // room for the last year's label
const MARGIN_TOP = 28; // room for figures written above the total
const YEARS_BETWEEN_TICKS = 4;
const LABEL_HALO = 3; // a band of page colour behind figures, so they read over the chart
const GAP_BETWEEN_BANDS = 1.5;
const PICTURE_ASPECT = 10 / 16; // a story picture's height for its width
const LABEL_INSET = 4; // how far a first or last year's figure may reach past its dot

/** What a stacked chart shows. */
export interface StackedView {
	show: 'total' | 'groups';
	highlight: string[]; // groups kept in colour, the others grey; empty keeps all in colour
	marks: number[]; // years whose figures are written on the chart
}

/** One band of the chart, bottom first. */
export interface Band {
	name: string;
	colour: string;
	values: number[];
}

interface Point {
	band: string;
	year: number;
	value: number;
	bottom: number;
	top: number;
	colour: string;
}

/**
 * The bands to draw: the largest groups in their own colours (bottom first),
 * the rest as one grey band named `otherName`, or one band for the total.
 */
export function stackedBands(
	figures: GroupedFigures,
	view: StackedView,
	names: { total: string; other: string }
): Band[] {
	const filled = (values: (number | null)[]) => values.map((value) => value ?? 0);
	const sum = (groups: { values: (number | null)[] }[]) =>
		figures.years.map((_, index) =>
			groups.reduce((total, group) => total + (group.values[index] ?? 0), 0)
		);

	if (view.show === 'total') {
		return [{ name: names.total, colour: HIGHLIGHT_COLOUR, values: sum(figures.groups) }];
	}
	const coloured = figures.groups.slice(0, LINE_COLOURS.length);
	const rest = figures.groups.slice(LINE_COLOURS.length);
	const kept = (name: string) => view.highlight.length === 0 || view.highlight.includes(name);
	const bands = coloured.map((group, index) => ({
		name: group.name,
		colour: kept(group.name) ? LINE_COLOURS[index] : CHART_GREY,
		values: filled(group.values)
	}));
	if (rest.length > 0) bands.push({ name: names.other, colour: CHART_GREY, values: sum(rest) });
	return bands;
}

/**
 * The Plot options for a story's picture on the home and listing pages: the
 * bands alone, with no axes or figures (too small to read at that size). The
 * page writes the years and key beside it, and the picture's description
 * carries its meaning.
 */
export function stackedPicture(
	figures: GroupedFigures,
	bands: Band[],
	width = CHART_WIDTH
): Plot.PlotOptions {
	const points = stackedPoints(figures, bands);
	return {
		width,
		height: Math.round(width * PICTURE_ASPECT),
		margin: 0,
		x: { axis: null },
		y: { axis: null, zero: true },
		marks: [
			Plot.areaY(points, {
				x: 'year',
				y1: 'bottom',
				y2: 'top',
				z: 'band',
				fill: 'colour',
				stroke: PAGE_COLOUR,
				strokeWidth: GAP_BETWEEN_BANDS
			})
		]
	};
}

/** Each band's bottom and top edge in each year, the bands stacked in order. */
function stackedPoints(figures: GroupedFigures, bands: Band[]): Point[] {
	const points: Point[] = [];
	figures.years.forEach((year, index) => {
		let bottom = 0;
		for (const band of bands) {
			const value = band.values[index];
			points.push({
				band: band.name,
				year,
				value,
				bottom,
				top: bottom + value,
				colour: band.colour
			});
			bottom += value;
		}
	});
	return points;
}

/**
 * Figures written on the chart, kept inside it: those at the first year run
 * rightwards from it and those at the last year leftwards, rather than
 * spilling over the axis or the edge.
 */
function insideTheChart<T extends { year: number }>(
	labels: T[],
	years: number[],
	options: Plot.TextOptions
): Plot.Markish[] {
	const first = years[0];
	const last = years.at(-1);
	return [
		Plot.text(
			labels.filter((label) => label.year === first),
			{ ...options, textAnchor: 'start', dx: -LABEL_INSET }
		),
		Plot.text(
			labels.filter((label) => label.year !== first && label.year !== last),
			options
		),
		Plot.text(
			labels.filter((label) => label.year === last),
			{ ...options, textAnchor: 'end', dx: LABEL_INSET }
		)
	];
}

/** The Plot options for a stacked area chart (drawn with drawChart). */
export function stackedChart(
	figures: GroupedFigures,
	bands: Band[],
	view: StackedView,
	format: (value: number) => string,
	width = CHART_WIDTH
): Plot.PlotOptions {
	const points = stackedPoints(figures, bands);
	const totals = figures.years.map((year) => {
		const atYear = points.filter((point) => point.year === year);
		return { year, value: atYear.reduce((total, point) => total + point.value, 0) };
	});

	// Figures written on the chart: highlighted bands at their middle, or else the total on top.
	const marked = (year: number) => view.marks.includes(year);
	const bandLabels =
		view.show === 'groups' && view.highlight.length > 0
			? points.filter((point) => marked(point.year) && view.highlight.includes(point.band))
			: [];
	const totalLabels = bandLabels.length > 0 ? [] : totals.filter((total) => marked(total.year));
	const describe = (point: Point) =>
		`${point.band}, ${fiscalYearLabel(point.year)}: ${format(point.value)}`;
	const halo = {
		stroke: PAGE_COLOUR,
		strokeWidth: LABEL_HALO,
		fill: 'currentColor',
		fontWeight: 600
	};

	return {
		width,
		height: HEIGHT,
		marginLeft: MARGIN_LEFT,
		marginRight: MARGIN_RIGHT,
		marginTop: MARGIN_TOP,
		x: {
			label: null,
			ticks: figures.years.filter((year) => (year - figures.years[0]) % YEARS_BETWEEN_TICKS === 0),
			tickFormat: (year: number) => fiscalYearLabel(year)
		},
		y: { label: null, grid: true, zero: true, tickFormat: format },
		marks: [
			Plot.areaY(points, {
				x: 'year',
				y1: 'bottom',
				y2: 'top',
				z: 'band',
				fill: 'colour',
				stroke: PAGE_COLOUR,
				strokeWidth: GAP_BETWEEN_BANDS
			}),
			Plot.ruleY([0]),
			...insideTheChart(bandLabels, figures.years, {
				x: 'year',
				y: (point: Point) => (point.bottom + point.top) / 2,
				text: (point: Point) => format(point.value),
				...halo
			}),
			Plot.dot(totalLabels, { x: 'year', y: 'value', r: 3.5, fill: 'currentColor' }),
			...insideTheChart(totalLabels, figures.years, {
				x: 'year',
				y: 'value',
				text: (total: { value: number }) => format(total.value),
				dy: -12,
				...halo
			}),
			// Invisible targets in each band, so hovering shows its figure.
			Plot.dot(points, {
				x: 'year',
				y: (point: Point) => (point.bottom + point.top) / 2,
				r: 8,
				fill: PAGE_COLOUR,
				fillOpacity: 0,
				title: describe
			})
		]
	};
}
