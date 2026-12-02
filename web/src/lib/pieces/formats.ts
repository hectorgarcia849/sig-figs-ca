/**
 * How a piece's figures are written, named in Markdown, e.g. format="dollars".
 */
import { formatDollars, formatPercent, formatTotal } from '#lib/text/format.ts';

export const FORMATS = {
	dollars: (value: number) => formatDollars(value), // $5,738
	totals: (value: number) => formatTotal(value, 'axis'), // $92B
	percent: (value: number) => formatPercent(value, 'axis') // 7.6%
};

export type FormatName = keyof typeof FORMATS;
