import { describe, expect, it } from 'vitest';
import {
	fiscalYearLabel,
	formatChange,
	formatCount,
	formatDate,
	formatDollars,
	formatMeasure,
	formatMonth,
	formatPercent,
	formatTotal
} from './format.ts';

describe('totals', () => {
	it('stays in billions from $1B up', () => {
		expect(formatTotal(92_322_000_000)).toBe('$92.3B');
		expect(formatTotal(1_137_100_000_000)).toBe('$1,137.1B');
	});

	it('uses millions below a billion', () => {
		expect(formatTotal(519_700_000)).toBe('$519.7M');
	});

	it('uses whole dollars below a million, and keeps the sign', () => {
		expect(formatTotal(377_000)).toBe('$377,000');
		expect(formatTotal(-651_000_000)).toBe('-$651.0M');
	});
});

describe('other measures', () => {
	it('writes per-person amounts in whole dollars', () => {
		expect(formatDollars(5737.72)).toBe('$5,738');
	});

	it('writes shares of GDP with one decimal', () => {
		expect(formatPercent(7.5998)).toBe('7.6%');
	});

	it('drops a ".0" on chart axes only', () => {
		expect(formatTotal(10_000_000_000)).toBe('$10.0B');
		expect(formatTotal(10_000_000_000, 'axis')).toBe('$10B');
		expect(formatMeasure('percent_of_gdp', 5, 'axis')).toBe('5%');
	});

	it('picks the right style for each measure', () => {
		expect(formatMeasure('amount', 92_322_000_000)).toBe('$92.3B');
		expect(formatMeasure('amount_real_per_person', 5737.72)).toBe('$5,738');
		expect(formatMeasure('percent_of_gdp', 16.48)).toBe('16.5%');
	});
});

describe('changes', () => {
	it('gives money changes in percent and share of GDP in points, with a sign', () => {
		expect(formatChange('amount', 4.21)).toBe('+4.2%');
		expect(formatChange('amount_per_person', -1.05)).toBe('-1.1%');
		expect(formatChange('percent_of_gdp', 0.3)).toBe('+0.3 percentage points');
	});
});

describe('years, counts and dates', () => {
	it('writes fiscal years', () => {
		expect(fiscalYearLabel(2024)).toBe('2024-25');
		expect(fiscalYearLabel(2099)).toBe('2099-00');
	});

	it('writes counts, dates and months', () => {
		expect(formatCount(1207)).toBe('1,207');
		expect(formatDate('2025-11-27')).toBe('November 27, 2025');
		expect(formatDate('2026-11-16T15:21:17')).toBe('November 16, 2026');
		expect(formatMonth('2026-11')).toBe('November 2026');
	});
});
