import { describe, expect, it } from 'vitest';
import { CHART_GREY, HIGHLIGHT_COLOUR, LINE_COLOURS } from '#lib/charts/draw.ts';
import { stackedBands } from '#lib/charts/stacked.ts';
import { groupedTable, namesListed, readGroupedCsv, yearsListed } from './data.ts';

const CSV = `Fiscal year,Purpose,Dollars per person
2008-09,Health,5334
2008-09,Defence,672
2009-10,Health,5578
2009-10,Defence,
`;

const NAMES = { total: 'Total', other: 'Other' };

describe("reading a piece's CSV", () => {
	it('groups the figures by name, largest in the latest year first', () => {
		const figures = readGroupedCsv(CSV);
		expect(figures.header).toEqual(['Fiscal year', 'Purpose', 'Dollars per person']);
		expect(figures.years).toEqual([2008, 2009]);
		expect(figures.groups).toEqual([
			{ name: 'Health', values: [5334, 5578] },
			{ name: 'Defence', values: [672, null] }
		]);
	});

	it('makes a table with one row per group', () => {
		const table = groupedTable(readGroupedCsv(CSV), (value) => `$${value}`);
		expect(table.columns).toEqual(['Purpose', '2008-09', '2009-10']);
		expect(table.rows[1]).toEqual({
			header: 'Defence',
			cells: [{ text: '$672' }, { text: '–' }]
		});
	});

	it('reads lists written in attributes', () => {
		expect(yearsListed('2008-09, 2024-25')).toEqual([2008, 2024]);
		expect(yearsListed('')).toEqual([]);
		expect(namesListed(' Health, Economic affairs ')).toEqual(['Health', 'Economic affairs']);
	});
});

describe('stacked chart bands', () => {
	// Nine groups in one year, worth 100 down to 92.
	const csv = [
		'Fiscal year,Group,Value',
		...Array.from({ length: 9 }, (_, index) => `2024-25,G${index + 1},${100 - index}`)
	].join('\n');
	const figures = readGroupedCsv(csv);

	it('colours the largest groups and adds the rest together as grey', () => {
		const bands = stackedBands(figures, { show: 'groups', highlight: [], marks: [] }, NAMES);
		expect(bands.map((band) => band.colour)).toEqual([...LINE_COLOURS, CHART_GREY]);
		expect(bands.at(-1)).toEqual({ name: 'Other', colour: CHART_GREY, values: [93 + 92] });
	});

	it('keeps a highlighted group in its colour and turns the others grey', () => {
		const bands = stackedBands(figures, { show: 'groups', highlight: ['G3'], marks: [] }, NAMES);
		expect(bands[2].colour).toBe(LINE_COLOURS[2]);
		expect(bands[0].colour).toBe(CHART_GREY);
	});

	it('shows one band for the total', () => {
		const bands = stackedBands(figures, { show: 'total', highlight: [], marks: [] }, NAMES);
		expect(bands).toEqual([{ name: 'Total', colour: HIGHLIGHT_COLOUR, values: [864] }]);
	});
});
