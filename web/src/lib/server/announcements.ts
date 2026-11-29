/**
 * The announcements page's data, read from news_items.json while the site is built.
 *
 * Only English articles are downloaded for now, so both languages' pages list
 * them (the French page links each one's French version where there is one).
 * When French articles are downloaded too, the French page can list those.
 */
import {
	announcementsIn,
	monthCounts,
	type Announcement,
	type MonthCount
} from '#lib/model/announcements.ts';
import type { NewsItem } from '#lib/model/types.ts';
import { readNewsItems } from './data.ts';

/** The language of the articles listed on both pages, for now. */
const LISTED_LANGUAGE: NewsItem['language'] = 'en';

const listed = (): NewsItem[] =>
	readNewsItems().filter((item) => item.language === LISTED_LANGUAGE);

/** Every month with announcements, newest first. */
export const announcementMonths = (): MonthCount[] => monthCounts(listed());

/** One month's announcements, newest first. */
export const announcementsOfMonth = (month: string): Announcement[] =>
	announcementsIn(listed(), month);
