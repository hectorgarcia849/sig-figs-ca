/**
 * The announcements page: another month loads when chosen, the filters narrow
 * the list, the choices are kept in the address, and no announcement's text is
 * shown. (Errors and accessibility on its default view are checked with every
 * page.) Builds without news show a short message instead, and these checks
 * are skipped.
 */
import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { blockingAccessibilityProblems, recordErrors } from './helpers.ts';

// The news the site was built from, to know which months it has.
const items: { published_date: string }[] = JSON.parse(
	readFileSync('data/news_items.json', 'utf-8')
);
const months = [...new Set(items.map((item) => item.published_date.slice(0, 7)))].sort().reverse();

const count = (page: Page) => page.locator('p.count');
// The announcements themselves, not the trail or other lists on the page.
const listed = (page: Page, inside = '') => page.locator(`ul.announcements > li${inside}`);

test('a build without news says there are no announcements yet', async ({ page }) => {
	test.skip(months.length > 0, 'This build has news.');
	await page.goto('/announcements', { waitUntil: 'networkidle' });
	await expect(page.getByText('No announcements yet.')).toBeVisible();
});

test.describe('with news', () => {
	test.skip(months.length < 2, 'This build has fewer than two months of news.');

	test('another month loads when chosen, and the choices go in the address', async ({ page }) => {
		const errors = recordErrors(page);
		await page.goto('/announcements', { waitUntil: 'networkidle' });
		await expect(count(page)).toHaveText(/ announcements? in /);

		await page.getByLabel('Month').selectOption(months[1]);
		await expect(page).toHaveURL(new RegExp(`\\?month=${months[1]}$`));
		await expect(listed(page).first()).toBeVisible();

		await page.getByLabel('Type').selectOption('backgrounders');
		await expect(page).toHaveURL(new RegExp(`\\?month=${months[1]}&type=backgrounders$`));
		for (const details of await listed(page, ' .details').allInnerTexts()) {
			expect(details).toMatch(/^Backgrounder ·/);
		}
		expect(await blockingAccessibilityProblems(page)).toEqual([]);
		expect(errors).toEqual([]);
	});

	test('choices in the address are applied when the page opens', async ({ page }) => {
		await page.goto(`/announcements?month=${months[1]}&type=newsreleases`, {
			waitUntil: 'networkidle'
		});
		await expect(page.getByLabel('Month')).toHaveValue(months[1]);
		await expect(page.getByLabel('Type')).toHaveValue('newsreleases');
	});

	test('a department with no announcements that month offers to show them all', async ({
		page
	}) => {
		await page.goto('/announcements?department=No%20such%20department', {
			waitUntil: 'networkidle'
		});
		await expect(page.getByText('No announcements match these choices.')).toBeVisible();
		await page.getByRole('button', { name: 'Show every announcement this month' }).click();
		await expect(page).toHaveURL(/\/announcements$/);
		await expect(listed(page).first()).toBeVisible();
	});

	test('every title links to Canada.ca', async ({ page }) => {
		await page.goto('/announcements', { waitUntil: 'networkidle' });
		for (const href of await listed(page, ' > a').evaluateAll((links) =>
			links.map((link) => link.getAttribute('href'))
		)) {
			expect(href).toMatch(/^https:\/\/www\.canada\.ca\//);
		}
	});
});
