/**
 * How numbers, years and dates are written, in Canadian English.
 *
 *     total dollars   $92.3B, $519.7M, $1,137.1B
 *     per person      $5,738
 *     share of GDP    7.6%
 *     fiscal year     2024-25
 *
 * Totals stay in billions from $1B up (never trillions), as in federal
 * budget documents, so amounts are easy to compare.
 */
import { messages } from './messages.ts';
import { isTotalDollars, type Measure } from '#lib/model/measures.ts';

/** Canadian English, for formatting numbers and dates. */
export const LOCALE = 'en-CA';

const BILLION = 1_000_000_000;
const MILLION = 1_000_000;

// Decimal places shown.
const TOTAL_DECIMALS = 1;
const PERCENT_DECIMALS = 1;

/**
 * Figures always show their decimal ("$10.0B"), so a column of them lines up;
 * labels on chart axes drop a ".0" ("$10B"), which reads more easily.
 */
export type Style = 'figure' | 'axis';

function decimal(value: number, decimals: number, style: Style): string {
	return new Intl.NumberFormat(LOCALE, {
		minimumFractionDigits: style === 'axis' ? 0 : decimals,
		maximumFractionDigits: decimals
	}).format(value);
}

/** Whole dollars: "$5,738". */
export function formatDollars(value: number): string {
	return new Intl.NumberFormat(LOCALE, {
		style: 'currency',
		currency: 'CAD',
		currencyDisplay: 'narrowSymbol',
		maximumFractionDigits: 0
	}).format(value);
}

/** A total amount: "$92.3B", "$519.7M", or whole dollars below a million. */
export function formatTotal(value: number, style: Style = 'figure'): string {
	const size = Math.abs(value);
	if (size < MILLION) return formatDollars(value);

	const [divisor, unit] = size >= BILLION ? [BILLION, 'B'] : [MILLION, 'M'];
	const number = decimal(size / divisor, TOTAL_DECIMALS, style);
	const sign = value < 0 ? '-' : '';
	return `${sign}$${number}${unit}`;
}

/** A share given in percent (7.5998 means 7.5998%): "7.6%". */
export function formatPercent(value: number, style: Style = 'figure'): string {
	return new Intl.NumberFormat(LOCALE, {
		style: 'percent',
		minimumFractionDigits: style === 'axis' ? 0 : PERCENT_DECIMALS,
		maximumFractionDigits: PERCENT_DECIMALS
	}).format(value / 100);
}

/** A value in whichever way its measure is written. */
export function formatMeasure(measure: Measure, value: number, style: Style = 'figure'): string {
	if (measure === 'percent_of_gdp') return formatPercent(value, style);
	if (isTotalDollars(measure)) return formatTotal(value, style);
	return formatDollars(value);
}

/**
 * A change from the year before, with its sign: "+4.2%" for money, or
 * "+0.3 percentage points" for share of GDP (see totals.changeFromYearBefore).
 */
export function formatChange(measure: Measure, change: number): string {
	const signed = (value: number, style: 'percent' | 'decimal') =>
		new Intl.NumberFormat(LOCALE, {
			style,
			minimumFractionDigits: PERCENT_DECIMALS,
			maximumFractionDigits: PERCENT_DECIMALS,
			signDisplay: 'exceptZero'
		}).format(value);
	return measure === 'percent_of_gdp'
		? messages.percentagePoints(signed(change, 'decimal'), change)
		: signed(change / 100, 'percent');
}

/** A fiscal year from its start year: 2024 is "2024-25". */
export function fiscalYearLabel(startYear: number): string {
	const endYear = startYear + 1;
	return `${startYear}-${String(endYear % 100).padStart(2, '0')}`;
}

/** A count: "1,207". */
export function formatCount(value: number): string {
	return new Intl.NumberFormat(LOCALE).format(value);
}

/** A date such as "2025-11-27" in words: "November 27, 2025". */
export function formatDate(isoDate: string): string {
	return new Intl.DateTimeFormat(LOCALE, { dateStyle: 'long', timeZone: 'UTC' }).format(
		new Date(`${isoDate.slice(0, 10)}T00:00:00Z`)
	);
}

/** A month such as "2026-11" in words: "November 2026". */
export function formatMonth(month: string): string {
	return new Intl.DateTimeFormat(LOCALE, {
		month: 'long',
		year: 'numeric',
		timeZone: 'UTC'
	}).format(new Date(`${month}-01T00:00:00Z`));
}
