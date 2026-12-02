/**
 * The previews on the tracker tiles, made while the site is built from the
 * same data as the trackers themselves. Which preview each tracker shows is
 * chosen in lib/trackers.ts.
 *
 * Each preview carries only what its small picture needs, plus a description
 * in words for screen readers. The riding map is simplified first: the full
 * shapes are far more detail than a tile can show.
 */
import { geoIdentity, geoPath } from 'd3-geo';
import { feature } from 'topojson-client';
import { presimplify, quantile, simplify } from 'topojson-simplify';
import type { GeometryCollection, Topology } from 'topojson-specification';
import { HIGHLIGHT_COLOUR, LINE_COLOURS } from '#lib/charts/draw.ts';
import { DEFAULT_GOVERNMENTS } from '#lib/model/compare.ts';
import { provincesAndTerritories } from '#lib/model/governments.ts';
import { functionName, governmentName } from '#lib/model/names.ts';
import { latestGeneralElection, partyColour, ridingSummaries } from '#lib/model/ridings.ts';
import { sumSeries } from '#lib/model/totals.ts';
import type { Measure } from '#lib/model/measures.ts';
import type { SpendingRow } from '#lib/model/types.ts';
import { fiscalYearLabel, formatMeasure } from '#lib/text/format.ts';
import { messages } from '#lib/text/messages.ts';
import { TRACKERS, type PreviewChart } from '#lib/trackers.ts';
import {
	functionIds,
	readElectionCandidates,
	readElectionDistricts,
	readElections,
	readFunctions,
	readJurisdictions,
	readMeta,
	readRidingMap,
	readRidings,
	readSpending
} from './data.ts';
import { fiscalYears, spendingSeries } from './series.ts';

export type Preview =
	| {
			kind: 'lines';
			years: number[];
			lines: { name: string; colour: string; values: (number | null)[] }[];
			description: string;
	  }
	| { kind: 'bars'; bars: { name: string; value: number }[]; description: string }
	| {
			kind: 'map';
			width: number;
			height: number;
			shapes: { d: string; colour: string }[];
			description: string;
	  }
	| { kind: 'image'; src: string; alt: string };

// The map is drawn this wide, in its own units; the tile scales it to fit.
const MAP_WIDTH = 360;
// The share of the map's points kept when simplifying: enough to keep the
// country's shape and the larger ridings, at a small fraction of the size.
const MAP_POINTS_KEPT = 0.015;
// Decimal places kept in the map's coordinates.
const MAP_DIGITS = 0;

// Images a tile may show instead of a chart, by file name.
const IMAGES = import.meta.glob<string>('/src/lib/assets/trackers/*', {
	eager: true,
	query: '?url',
	import: 'default'
});

let made: Record<string, Preview | null> | undefined;

/** Each tracker's preview, by the tracker's address. Made once per build. */
export function trackerPreviews(): Record<string, Preview | null> {
	made ??= Object.fromEntries(
		TRACKERS.map((tracker): [string, Preview | null] => {
			const choice = tracker.preview as
				{ chart: PreviewChart } | { image: string; alt: string } | null;
			if (choice === null) return [tracker.address, null];
			if ('image' in choice) return [tracker.address, imagePreview(choice.image, choice.alt)];
			return [tracker.address, CHARTS[choice.chart]()];
		})
	);
	return made;
}

const CHARTS: Record<PreviewChart, () => Preview> = {
	'total-over-time': totalOverTime,
	'compare-over-time': compareOverTime,
	'governments-per-person': governmentsPerPerson,
	'functions-latest-year': functionsLatestYear,
	'ridings-map': ridingsMap
};

const text = messages.previews;

/** The years every series covers, oldest first. */
function years(): number[] {
	const meta = readMeta();
	return fiscalYears(meta.first_fiscal_year, meta.latest_fiscal_year);
}

/** One government's total across the 10 functions, each year, in one measure. */
function totalOf(rows: SpendingRow[], measure: Measure): (number | null)[] {
	const functions = new Set(functionIds());
	const parts = spendingSeries(
		rows.filter((row) => row.transfers === 'included' && functions.has(row.function_id)),
		years()
	);
	return sumSeries(parts).values[measure];
}

/** Where the money goes: all governments' total, each year, in dollars. */
function totalOverTime(): Preview {
	const all = years();
	const values = totalOf(
		readSpending().filter((row) => row.view === 'canada'),
		'amount'
	);
	return {
		kind: 'lines',
		years: all,
		lines: [{ name: messages.allGovernments, colour: HIGHLIGHT_COLOUR, values }],
		description: text.totalOverTime(
			fiscalYearLabel(all[0]),
			fiscalYearLabel(all.at(-1)!),
			formatMeasure('amount', values[0] ?? 0),
			formatMeasure('amount', values.at(-1) ?? 0)
		)
	};
}

/** Compare: its default governments, per person, each year (province-wide). */
function compareOverTime(): Preview {
	const rows = readSpending().filter((row) => row.view === 'province_wide');
	const jurisdictions = readJurisdictions();
	const lines = DEFAULT_GOVERNMENTS.map((code, index) => ({
		name: governmentName(jurisdictions, code),
		colour: LINE_COLOURS[index],
		values: totalOf(
			rows.filter((row) => row.jurisdiction === code),
			'amount_per_person'
		)
	}));
	const all = years();
	return {
		kind: 'lines',
		years: all,
		lines,
		description: text.compareOverTime(
			lines.map((line) => line.name),
			fiscalYearLabel(all[0]),
			fiscalYearLabel(all.at(-1)!)
		)
	};
}

/** Governments: each province and territory per person in the latest year, largest first. */
function governmentsPerPerson(): Preview {
	const rows = readSpending().filter((row) => row.view === 'province_wide');
	const bars = provincesAndTerritories(readJurisdictions())
		.map((place) => ({
			name: place.name_en,
			value: totalOf(
				rows.filter((row) => row.jurisdiction === place.code),
				'amount_per_person'
			).at(-1)
		}))
		.filter((bar): bar is { name: string; value: number } => typeof bar.value === 'number')
		.sort((a, b) => b.value - a.value);
	const lowest = bars.at(-1)!;
	const highest = bars[0];
	return {
		kind: 'bars',
		bars,
		description: text.governmentsPerPerson(
			fiscalYearLabel(years().at(-1)!),
			lowest.name,
			formatMeasure('amount_per_person', lowest.value),
			highest.name,
			formatMeasure('amount_per_person', highest.value)
		)
	};
}

/** Functions: all governments' spending on each function in the latest year, largest first. */
function functionsLatestYear(): Preview {
	const latest = years().at(-1)!;
	const functions = new Set(functionIds());
	const names = readFunctions();
	const bars = readSpending()
		.filter(
			(row) =>
				row.view === 'canada' &&
				row.transfers === 'included' &&
				row.fiscal_year === latest &&
				functions.has(row.function_id) &&
				row.amount !== null
		)
		.map((row) => ({ name: functionName(names, row.function_id), value: row.amount as number }))
		.sort((a, b) => b.value - a.value);
	return {
		kind: 'bars',
		bars,
		description: text.functionsLatestYear(
			fiscalYearLabel(latest),
			bars.slice(0, 3).map((bar) => bar.name)
		)
	};
}

/** Ridings: every riding, simplified, coloured by the party that won it. */
function ridingsMap(): Preview {
	// A copy: simplifying changes the topology, and the full one is also published for the map.
	const full = structuredClone(readRidingMap()) as Parameters<typeof presimplify>[0];
	const weighted = presimplify(full);
	const topology = simplify(weighted, quantile(weighted, MAP_POINTS_KEPT));
	const ridings = feature(topology, topology.objects.ridings as GeometryCollection).features;
	const everything = { type: 'FeatureCollection' as const, features: ridings };

	const [[x0, y0], [x1, y1]] = geoPath(geoIdentity().reflectY(true)).bounds(everything);
	const height = Math.ceil((MAP_WIDTH * (y1 - y0)) / (x1 - x0));
	const path = geoPath(
		geoIdentity().reflectY(true).fitSize([MAP_WIDTH, height], everything)
	).digits(MAP_DIGITS);

	const election = latestGeneralElection(readElections());
	const partyOf = new Map(
		ridingSummaries(
			readRidings(),
			readElectionDistricts(),
			readElectionCandidates(),
			election.code
		).map((summary) => [summary.code, summary.party])
	);
	return {
		kind: 'map',
		width: MAP_WIDTH,
		height,
		shapes: ridings
			.map((riding) => ({
				d: path(riding) ?? '',
				colour: partyColour(partyOf.get(String(riding.id)) ?? '')
			}))
			.filter((shape) => shape.d !== ''),
		description: text.ridingsMap(ridings.length, election.name_en)
	};
}

/** A picture from src/lib/assets/trackers/; the build stops if the file is not there. */
function imagePreview(file: string, alt: string): Preview {
	const src = IMAGES[`/src/lib/assets/trackers/${file}`];
	if (!src) throw new Error(`Tracker preview image not found: src/lib/assets/trackers/${file}`);
	return { kind: 'image', src, alt };
}
