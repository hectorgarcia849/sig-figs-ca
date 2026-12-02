// The announcements page: every month with announcements, and the newest
// month's announcements, built into the page. Other months are loaded by the
// page when chosen (/data/announcements/<month>.json).
import { announcementMonths, announcementsOfMonth } from '#lib/server/announcements.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = () => {
	const months = announcementMonths();
	const newestMonth = months[0]?.month ?? null;
	return {
		months,
		newestMonth,
		newestAnnouncements: newestMonth ? announcementsOfMonth(newestMonth) : []
	};
};
