import { describe, expect, it } from 'vitest';
import {
	DEFAULT_VIEW,
	announcementViewQuery,
	announcementsIn,
	byDay,
	departmentsIn,
	monthCounts,
	passesFilters,
	readAnnouncementView
} from './announcements.ts';
import type { NewsItem } from './types.ts';

const item = (
	number: number,
	day: string,
	type: NewsItem['type'] = 'newsreleases',
	departments: string[] = []
): NewsItem => ({
	link: `https://www.canada.ca/en/news/${number}.html`,
	language: 'en',
	type,
	title: `Article ${number}`,
	published_date: day,
	departments,
	other_language_link: null
});

const ITEMS: NewsItem[] = [
	item(4, '2026-11-27', 'backgrounders', ['Health Canada']),
	item(3, '2026-11-27', 'newsreleases', ['Department of Finance Canada', 'Health Canada']),
	item(2, '2026-11-02'),
	item(1, '2026-10-31', 'newsreleases', ['Agriculture and Agri-Food Canada'])
];

describe('months', () => {
	it('counts each month, newest first', () => {
		expect(monthCounts(ITEMS)).toEqual([
			{ month: '2026-11', count: 3 },
			{ month: '2026-10', count: 1 }
		]);
	});

	it("lists one month's announcements, newest first", () => {
		expect(announcementsIn(ITEMS, '2026-11').map((each) => each.title)).toEqual([
			'Article 4',
			'Article 3',
			'Article 2'
		]);
	});

	it('groups announcements by day, keeping their order', () => {
		const days = byDay(announcementsIn(ITEMS, '2026-11'));
		expect(days.map((day) => [day.day, day.announcements.length])).toEqual([
			['2026-11-27', 2],
			['2026-11-02', 1]
		]);
	});
});

describe('filters', () => {
	const november = announcementsIn(ITEMS, '2026-11');

	it('lists the departments named in a month, alphabetically', () => {
		expect(departmentsIn(november, 'en')).toEqual([
			'Department of Finance Canada',
			'Health Canada'
		]);
	});

	it('keeps announcements of the chosen type and department', () => {
		const shown = (view: typeof DEFAULT_VIEW) =>
			november.filter((each) => passesFilters(each, view)).map((each) => each.title);
		expect(shown(DEFAULT_VIEW)).toHaveLength(3);
		expect(shown({ ...DEFAULT_VIEW, type: 'backgrounders' })).toEqual(['Article 4']);
		expect(shown({ ...DEFAULT_VIEW, department: 'Health Canada' })).toEqual([
			'Article 4',
			'Article 3'
		]);
		// An announcement whose department is not known yet passes only without one chosen.
		expect(shown({ ...DEFAULT_VIEW, department: 'Health Canada' })).not.toContain('Article 2');
	});
});

describe('the address', () => {
	const months = ['2026-11', '2026-10'];

	it('reads the choices, keeping only real months and types', () => {
		const read = (query: string) => readAnnouncementView(new URLSearchParams(query), months);
		expect(read('month=2026-10&type=backgrounders&department=Health%20Canada')).toEqual({
			month: '2026-10',
			type: 'backgrounders',
			department: 'Health Canada'
		});
		expect(read('month=1999-01&type=speeches&department=')).toEqual(DEFAULT_VIEW);
	});

	it('writes the choices back, and nothing for the default view', () => {
		expect(announcementViewQuery(DEFAULT_VIEW)).toBe('');
		const view = { month: '2026-10', type: 'newsreleases' as const, department: 'Health Canada' };
		const query = announcementViewQuery(view);
		expect(query).toBe('month=2026-10&type=newsreleases&department=Health+Canada');
		expect(readAnnouncementView(new URLSearchParams(query), months)).toEqual(view);
	});
});
