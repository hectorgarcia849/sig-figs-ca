/**
 * The Plot options for the small charts on the tracker tiles: lines or bars
 * alone, with no axes or labels (too small to read at that size). Each tile
 * describes its chart in words for screen readers.
 */
import * as Plot from '@observablehq/plot';
import { CHART_WIDTH, HIGHLIGHT_COLOUR } from './draw.ts';

const ASPECT = 3 / 4; // a preview's height for its width
const MARGIN = 16;
const LINE_WIDTH = 3;
const BAR_GAP = 0.3; // the space between bars, as a share of each bar's band

/** Lines over the years, one per series, from zero. A missing figure leaves a gap. */
export function linesPreview(
	years: number[],
	lines: { name: string; colour: string; values: (number | null)[] }[],
	width = CHART_WIDTH
): Plot.PlotOptions {
	return {
		width,
		height: Math.round(width * ASPECT),
		margin: MARGIN,
		x: { axis: null },
		y: { axis: null, zero: true },
		marks: lines.map((line) =>
			Plot.line(
				years.map((year, index) => ({ year, value: line.values[index] })),
				{
					x: 'year',
					y: 'value',
					stroke: line.colour,
					strokeWidth: LINE_WIDTH
				}
			)
		)
	};
}

/** Horizontal bars, in the order given (largest first). */
export function barsPreview(
	bars: { name: string; value: number }[],
	width = CHART_WIDTH
): Plot.PlotOptions {
	return {
		width,
		height: Math.round(width * ASPECT),
		margin: MARGIN,
		x: { axis: null },
		y: { axis: null, domain: bars.map((bar) => bar.name), padding: BAR_GAP },
		marks: [Plot.barX(bars, { x: 'value', y: 'name', fill: HIGHLIGHT_COLOUR, rx: 2 })]
	};
}
