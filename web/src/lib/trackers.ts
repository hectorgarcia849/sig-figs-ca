/**
 * The trackers: the site's live pages, updated by each build. Listed on the
 * home page, on /trackers, and used by the navigation to mark "Trackers" as
 * the current section on any of their pages.
 *
 * Each tracker's tile shows a preview above its name, chosen here:
 *   - { chart: '...' }  one of PREVIEW_CHARTS, drawn from the build's data
 *                       (see server/previews.ts);
 *   - { image: 'file.jpg', alt: '...' }  a picture in src/lib/assets/trackers/;
 *   - null              no preview yet.
 */
import { messages } from '#lib/text/messages.ts';

/** The charts a tile can preview: small, wordless versions of a tracker's charts. */
export const PREVIEW_CHARTS = [
	'total-over-time', // all governments' total spending, each year
	'compare-over-time', // Compare's default governments, per person, each year
	'governments-per-person', // each province and territory, per person, latest year
	'functions-latest-year', // all governments' spending on each function, latest year
	'ridings-map' // the ridings, coloured by the winning party
] as const;
export type PreviewChart = (typeof PREVIEW_CHARTS)[number];

export type PreviewChoice = { chart: PreviewChart } | { image: string; alt: string } | null;

export const TRACKERS = [
	{
		address: '/where-the-money-goes',
		showsDataDate: true, // its figures come from the build's Statistics Canada data
		text: messages.trackers.whereMoneyGoes,
		preview: { chart: 'total-over-time' } // the page's first chart
	},
	{
		address: '/governments',
		showsDataDate: true, // its figures come from the build's Statistics Canada data
		text: messages.trackers.governments,
		preview: { chart: 'governments-per-person' } // the page's table, as bars
	},
	{
		address: '/functions',
		showsDataDate: true, // its figures come from the build's Statistics Canada data
		text: messages.trackers.functions,
		preview: { chart: 'functions-latest-year' } // the page's table, as bars
	},
	{
		address: '/compare',
		showsDataDate: true, // its figures come from the build's Statistics Canada data
		text: messages.trackers.compare,
		preview: { chart: 'compare-over-time' } // the page's first chart
	},
	{
		address: '/ridings',
		showsDataDate: false,
		text: messages.trackers.ridings,
		preview: { chart: 'ridings-map' } // the page's map
	},
	{
		address: '/announcements',
		showsDataDate: false,
		text: messages.trackers.announcements,
		preview: null // an image to come
	}
] as const satisfies readonly {
	address: string;
	showsDataDate: boolean;
	text: object;
	preview: PreviewChoice;
}[];

export type TrackerAddress = (typeof TRACKERS)[number]['address'];

/** The tracker a page belongs to, e.g. Governments for /governments/on, if any. */
export function trackerOf(pathname: string): (typeof TRACKERS)[number] | undefined {
	return TRACKERS.find(
		(tracker) => pathname === tracker.address || pathname.startsWith(`${tracker.address}/`)
	);
}

/** Whether a page address belongs to the trackers, e.g. /governments/on. */
export function isTrackerPage(pathname: string): boolean {
	return pathname === '/trackers' || trackerOf(pathname) !== undefined;
}
