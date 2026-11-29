/**
 * The announcements page: Government of Canada news releases and backgrounders,
 * one month at a time, newest first.
 *
 * Each announcement is a citation only: its title (linking to Canada.ca), day,
 * type and departments. The site never shows an announcement's text.
 *
 * The choices (month, type, department) live in the address, like Ridings:
 * /en/announcements?month=2026-10&type=backgrounders&department=Health%20Canada
 * Without a month, the page shows the newest one.
 */
import type { NewsItem, NewsType } from './types.ts';

/** The kinds of news listed, in the order the type picker offers them. */
export const NEWS_TYPES: readonly NewsType[] = ['newsreleases', 'backgrounders'];

/** One announcement, as the page shows it. */
export interface Announcement {
	link: string;
	type: NewsType;
	title: string;
	day: string; // "2026-11-27"
	departments: string[]; // empty until the article's page has been downloaded
	language: NewsItem['language'];
	otherLanguageLink: string | null;
}

/** How many announcements a month has. */
export interface MonthCount {
	month: string; // "2026-11"
	count: number;
}

/** The choices on the page. A null month means the newest one. */
export interface AnnouncementView {
	month: string | null;
	type: NewsType | null;
	department: string | null;
}

export const DEFAULT_VIEW: AnnouncementView = { month: null, type: null, department: null };

// The address's query parameters.
const PARAMETERS = { month: 'month', type: 'type', department: 'department' } as const;

/** The month of a day: "2026-11-27" -> "2026-11". */
export const monthOf = (day: string): string => day.slice(0, 7);

/** A news item as the page shows it. */
export function toAnnouncement(item: NewsItem): Announcement {
	return {
		link: item.link,
		type: item.type,
		title: item.title,
		day: item.published_date,
		departments: item.departments,
		language: item.language,
		otherLanguageLink: item.other_language_link
	};
}

/** Every month that has announcements, with how many, newest first. */
export function monthCounts(items: NewsItem[]): MonthCount[] {
	const counts = new Map<string, number>();
	for (const item of items) {
		const month = monthOf(item.published_date);
		counts.set(month, (counts.get(month) ?? 0) + 1);
	}
	return [...counts]
		.map(([month, count]) => ({ month, count }))
		.sort((a, b) => b.month.localeCompare(a.month));
}

/** One month's announcements, newest first. */
export function announcementsIn(items: NewsItem[], month: string): Announcement[] {
	return items
		.filter((item) => monthOf(item.published_date) === month)
		.sort((a, b) => b.published_date.localeCompare(a.published_date))
		.map(toAnnouncement);
}

/** The choices in an address's query, keeping only real months and types. */
export function readAnnouncementView(search: URLSearchParams, months: string[]): AnnouncementView {
	const month = search.get(PARAMETERS.month);
	const type = search.get(PARAMETERS.type);
	const department = search.get(PARAMETERS.department)?.trim();
	return {
		month: month && months.includes(month) ? month : null,
		type: NEWS_TYPES.find((each) => each === type) ?? null,
		department: department || null
	};
}

/** The query for some choices, without the "?"; empty for the default view. */
export function announcementViewQuery(view: AnnouncementView): string {
	const query = new URLSearchParams();
	if (view.month) query.set(PARAMETERS.month, view.month);
	if (view.type) query.set(PARAMETERS.type, view.type);
	if (view.department) query.set(PARAMETERS.department, view.department);
	return query.toString();
}

/** Whether an announcement passes the type and department filters. */
export function passesFilters(announcement: Announcement, view: AnnouncementView): boolean {
	return (
		(view.type === null || announcement.type === view.type) &&
		(view.department === null || announcement.departments.includes(view.department))
	);
}

/** The departments named in some announcements, in alphabetical order. */
export function departmentsIn(announcements: Announcement[], lang: 'en' | 'fr'): string[] {
	const names = new Set(announcements.flatMap((announcement) => announcement.departments));
	return [...names].sort((a, b) => a.localeCompare(b, lang));
}

/** Announcements grouped by day, keeping their order (newest first). */
export function byDay(
	announcements: Announcement[]
): { day: string; announcements: Announcement[] }[] {
	const days: { day: string; announcements: Announcement[] }[] = [];
	for (const announcement of announcements) {
		const last = days.at(-1);
		if (last?.day === announcement.day) last.announcements.push(announcement);
		else days.push({ day: announcement.day, announcements: [announcement] });
	}
	return days;
}
