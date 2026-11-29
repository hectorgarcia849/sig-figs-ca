// /data/announcements/<month>.json, e.g. 2026-10.json: one month's announcements,
// loaded by the announcements page when that month is chosen (the newest month
// is built into the page). Built once per month, with the site.
import { error, json } from '@sveltejs/kit';
import { announcementMonths, announcementsOfMonth } from '#lib/server/announcements.ts';
import type { EntryGenerator, RequestHandler } from './$types';

export const prerender = true;

const months = () => announcementMonths().map((each) => each.month);

export const entries: EntryGenerator = () => months().map((month) => ({ month }));

export const GET: RequestHandler = ({ params }) => {
	if (!months().includes(params.month)) error(404, `No announcements for ${params.month}`);
	return json(announcementsOfMonth(params.month));
};
