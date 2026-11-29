/**
 * The shape of each file "pst export" writes to web/data/.
 *
 * Column names match the views in schema/serving.sql. If the export changes,
 * change these to match (later they will be generated from the API).
 */

/** The four ways of counting spending. Every page says which one it shows. */
export type View = 'federal' | 'province_wide' | 'provincial_government' | 'canada';

/** Whether transfers to other governments are counted in the amount. */
export type Transfers = 'included' | 'excluded';

/** meta.json: the build the data came from, and every source. */
export interface Meta {
	build_id: string;
	built_at: string; // UTC, e.g. "2026-11-16T15:21:17"
	base_year: number; // real dollars are in this fiscal year's dollars
	first_fiscal_year: number;
	latest_fiscal_year: number;
	sources: Source[];
}

/** One Statistics Canada table or Elections Canada file behind the figures. */
export interface Source {
	source_id: string; // e.g. "statcan-10100005", "elections-ge45_results_by_candidate"
	publisher: string;
	table_number: string | null; // e.g. "10-10-0005-01"; Elections Canada files have none
	title_en: string;
	title_fr: string;
	release: string; // e.g. "2025-11-27"
	url_en: string;
	url_fr: string;
	doi: string | null; // Elections Canada files have none
	licence: string;
	licence_url: string;
}

/** jurisdictions.json: Canada and the 13 provinces and territories. */
export interface Jurisdiction {
	code: string; // "ca", "on", ...
	name_en: string;
	name_fr: string;
	kind: 'country' | 'province' | 'territory';
	sort_order: number;
}

/** functions.json: the 10 COFOG functions and their sub-functions. */
export interface GovernmentFunction {
	function_id: string; // "707" (health), "7073" (hospital services), ...
	level: 1 | 2;
	parent_id: string | null;
	name_en: string;
	name_fr: string;
	sort_order: number;
}

/** Whether a figure is the first estimate, revised, or final (null: not flagged). */
export type RevisionStatus = 'preliminary' | 'revised' | null;

/** The measures every figure is shown in. */
export interface Measures {
	amount: number; // dollars
	amount_real: number; // in base-year dollars
	amount_per_person: number;
	amount_real_per_person: number;
	percent_of_gdp: number;
	gdp_method: 'exact' | 'blended' | 'partial';
	revision_status: RevisionStatus;
	release: string;
	source_id: string;
	vector: string; // Statistics Canada's ID for the series
}

/** spending.json: one view, jurisdiction, function, fiscal year and transfers choice. */
export interface SpendingRow extends Measures {
	view: View;
	jurisdiction: string;
	function_id: string;
	fiscal_year: number; // start year: 2024 means 2024-25
	transfers: Transfers;
	transfers_to_governments: number | null;
}

/** municipal_transfers.json: what municipalities received from other governments. */
export interface MunicipalTransferRow extends Measures {
	jurisdiction: string;
	fiscal_year: number;
}

// --- What pages receive -----------------------------------------------------

/** The five measures, by name. */
export type MeasureValues = Pick<
	Measures,
	'amount' | 'amount_real' | 'amount_per_person' | 'amount_real_per_person' | 'percent_of_gdp'
>;

/**
 * One line of figures over time, as pages receive it: every list holds one
 * entry per fiscal year, in the order of the page's `years` (null where there
 * is no figure). One series comes from one Statistics Canada vector.
 */
export interface MeasureSeries {
	jurisdiction: string;
	source_id: string;
	vector: string;
	values: { [Name in keyof MeasureValues]: (number | null)[] };
	revision_status: RevisionStatus[];
	gdp_method: (Measures['gdp_method'] | null)[];
}

/** A spending series: one view, jurisdiction, function and transfers choice. */
export interface SpendingSeries extends MeasureSeries {
	view: View;
	function_id: string;
	transfers: Transfers;
	transfers_to_governments: (number | null)[];
}

/** elections.json: the federal elections whose official results we use. */
export interface Election {
	code: string; // e.g. "ge45"
	name_en: string;
	name_fr: string;
	voting_day: string; // e.g. "2025-04-28"
	general: boolean; // true for a general election, false for a by-election
}

/** parties.json: every party a candidate stood for, with full and short names. */
export interface Party {
	code: string; // e.g. "ndp"
	name_en: string;
	name_fr: string;
	short_en: string; // e.g. "NDP"
	short_fr: string; // e.g. "NPD"
	sort_order: number;
}

/** ridings.json: the 343 federal ridings, by number, with their current names. */
export interface Riding {
	code: string; // the riding's number, e.g. "35105"
	name_en: string;
	name_fr: string;
	jurisdiction: string; // e.g. "on"
}

/** election_districts.json: one riding at one election. */
export interface ElectionDistrict {
	election: string;
	riding: string;
	name_at_election_en: string;
	name_at_election_fr: string;
	renamed: boolean; // whether the riding has been renamed since
	electors: number;
	valid_ballots: number;
	rejected_ballots: number;
	total_ballots: number;
	turnout_pct: number; // e.g. 66.9 for 66.9%
	release: string;
	source_id: string;
}

/** election_candidates.json: one candidate's result, most votes first in each riding. */
export interface ElectionCandidate {
	election: string;
	riding: string;
	candidate: string;
	party: string;
	votes: number;
	vote_share_pct: number;
	elected: boolean;
	incumbent: boolean; // the riding's MP going into the election
	margin_votes: number | null; // the winner's lead over the runner-up; winners only
	margin_pct: number | null;
	release: string;
	source_id: string;
}

/** The two kinds of Government of Canada news the site lists. */
export type NewsType = 'newsreleases' | 'backgrounders';

/**
 * news_items.json: one news article, as a citation only (no text), newest first.
 * Departments come from the article's own page, so they are empty until its
 * page has been downloaded.
 */
export interface NewsItem {
	link: string; // the article on Canada.ca
	language: 'en' | 'fr'; // the article's language
	type: NewsType;
	title: string;
	published_date: string; // e.g. "2026-11-27"
	departments: string[];
	other_language_link: string | null; // the same article in the other language
}
