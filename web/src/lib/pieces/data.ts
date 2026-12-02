/**
 * A piece's frozen figures, read from a CSV file in its data/ folder.
 *
 * Chart CSVs are "long": one row per year and group, in this column order
 * (the header names are free, so they can describe the figures):
 *
 *     fiscal_year,purpose,dollars_per_person
 *     2008-09,Health,5334
 *     2008-09,Education,3076
 *
 * The first column is a fiscal year ("2008-09"), the second names the group,
 * the third is the figure. Any further columns are kept for the download only.
 */
import { csvParseRows } from 'd3-dsv';
import type { TableData } from '#lib/charts/figures.ts';
import { fiscalYearLabel } from '#lib/text/format.ts';

/** One group's figure for each year, in the order of `years`. */
export interface Group {
	name: string;
	values: (number | null)[];
}

export interface GroupedFigures {
	header: string[]; // the CSV's column names
	rows: string[][]; // the CSV's rows, as written, for the download
	years: number[]; // fiscal years by start year, oldest first
	groups: Group[]; // largest in the latest year first
}

/** A fiscal year's start year from its label: "2008-09" is 2008. */
export function startYear(label: string): number {
	const year = Number.parseInt(label.trim().slice(0, 4), 10);
	if (Number.isNaN(year)) throw new Error(`Not a fiscal year: "${label}"`);
	return year;
}

/** Fiscal years listed in an attribute, e.g. "2008-09, 2024-25". Empty gives none. */
export function yearsListed(text: string | undefined): number[] {
	return (text ?? '')
		.split(',')
		.filter((each) => each.trim() !== '')
		.map(startYear);
}

/** Names listed in an attribute, e.g. "Health, Education". Empty gives none. */
export function namesListed(text: string | undefined): string[] {
	return (text ?? '')
		.split(',')
		.map((each) => each.trim())
		.filter((each) => each !== '');
}

/** Reads a long CSV (see above) into one series of figures per group. */
export function readGroupedCsv(raw: string): GroupedFigures {
	const [header, ...rows] = csvParseRows(raw.trim());
	const years = [...new Set(rows.map((row) => startYear(row[0])))].sort((a, b) => a - b);
	const byName = new Map<string, (number | null)[]>();
	for (const [year, name, value] of rows) {
		const values = byName.get(name) ?? years.map(() => null);
		byName.set(name, values);
		const figure = Number(value);
		const missing = value.trim() === '' || Number.isNaN(figure);
		values[years.indexOf(startYear(year))] = missing ? null : figure;
	}
	const latest = (group: Group) => group.values.at(-1) ?? 0;
	const groups = [...byName]
		.map(([name, values]) => ({ name, values }))
		.sort((a, b) => latest(b) - latest(a));
	return { header, rows, years, groups };
}

/** The figures as a table: one row per group, one column per year. */
export function groupedTable(
	figures: GroupedFigures,
	format: (value: number) => string
): TableData {
	return {
		columns: [figures.header[1] ?? '', ...figures.years.map(fiscalYearLabel)],
		rows: figures.groups.map((group) => ({
			header: group.name,
			cells: group.values.map((value) => ({ text: value === null ? '–' : format(value) }))
		}))
	};
}
