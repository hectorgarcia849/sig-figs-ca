/**
 * Draws a chart with Observable Plot and returns it as SVG markup.
 *
 * In the browser, Plot draws into the page as usual. While pages are built
 * there is no browser, so hooks.server.ts provides a lightweight stand-in
 * (linkedom) as globalThis.chartDocument. Either way the result is the same
 * markup, so every chart is already in the built HTML and the browser simply
 * redraws it when a switch changes.
 *
 * Colours follow the page's light or dark mode. Plot needs real colours to
 * draw with, so charts are drawn with the light mode's values and each one is
 * then swapped for its CSS variable (app.css), whose value depends on the mode.
 */
import * as Plot from '@observablehq/plot';

// Series colours in a fixed order, checked for colour-blind readers in both
// modes (the light values; app.css has both).
export const LINE_COLOURS = [
	'#257de0',
	'#f47230',
	'#00b894',
	'#f2a600',
	'#ee7fac',
	'#008a17',
	'#6a4ce2'
];
export const BAR_COLOUR = LINE_COLOURS[0];
export const HIGHLIGHT_COLOUR = '#8f5500';
// Fills that should look like the page itself, such as the inside of a dot.
export const PAGE_COLOUR = '#faf8f3';
// The "everything else" in a chart, drawn behind the series that matter.
export const CHART_GREY = '#c9c3b8';

// Each colour charts are drawn with, and the CSS variable it becomes.
const COLOUR_VARIABLES: Record<string, string> = {
	...Object.fromEntries(LINE_COLOURS.map((colour, i) => [colour, `--series-${i + 1}`])),
	[HIGHLIGHT_COLOUR]: '--color-accent',
	[PAGE_COLOUR]: '--color-background',
	[CHART_GREY]: '--color-chart-grey'
};

// Charts are drawn at this width and scale down to fit narrower screens.
export const CHART_WIDTH = 720;

// Text size in charts (Plot's own default, 10px, is hard to read).
const FONT_SIZE = '12px';

export function drawChart(options: Plot.PlotOptions): string {
	const document = globalThis.document ?? globalThis.chartDocument;
	if (!document) {
		throw new Error('No document to draw charts with (see hooks.server.ts).');
	}
	const chart = Plot.plot({
		width: CHART_WIDTH,
		style: { fontSize: FONT_SIZE },
		...options,
		document
	});
	removeInnerLabels(chart);
	return followMode(chart.outerHTML);
}

/** A chart colour as CSS that follows the mode, e.g. "var(--series-1)", for keys beside charts. */
export function modeColour(colour: string): string {
	const variable = COLOUR_VARIABLES[colour.toLowerCase()];
	return variable ? `var(${variable})` : colour;
}

/** Swaps each colour the chart was drawn with for its CSS variable. */
function followMode(markup: string): string {
	return markup.replace(
		/(fill|stroke)="(#[0-9a-f]{6})"/gi,
		(_, attribute, colour) => `${attribute}="${modeColour(colour)}"`
	);
}

/**
 * Plot names each part of a chart for screen readers ("line", "dot", "rule"),
 * which is not valid on those parts and tells a listener nothing. The chart's
 * container (Chart.svelte) already describes the whole chart in one sentence,
 * and the table under each chart gives every figure, so the names are removed.
 */
function removeInnerLabels(chart: Element): void {
	for (const part of chart.querySelectorAll('[aria-label]')) {
		part.removeAttribute('aria-label');
	}
}
