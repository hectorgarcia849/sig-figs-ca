/**
 * Ideas: the listing shows each with its photograph, and an idea's page has
 * its photographs with their credits. (Every idea page's errors and
 * accessibility are checked with every page.) Builds with no ideas skip these.
 */
import { expect, test, type Locator } from '@playwright/test';
import { ideaAddresses, recordErrors } from './helpers.ts';

const ideas = ideaAddresses();

// Whether each image has loaded, rather than showing a broken picture.
const loaded = (images: Locator) =>
	images.evaluateAll((all) => all.map((image) => (image as HTMLImageElement).naturalWidth > 0));

test.describe('with ideas', () => {
	test.skip(ideas.length === 0, 'This build has no ideas.');

	test('the ideas listing shows every idea with its photograph', async ({ page }) => {
		await page.goto('/ideas', { waitUntil: 'networkidle' });
		const rows = page.locator('main article');
		await expect(rows).toHaveCount(ideas.length);
		await expect(rows.first().locator('.piece-label')).toContainText('Idea ·');
		const photos = rows.locator('img');
		await photos.last().scrollIntoViewIfNeeded();
		expect(await loaded(photos)).toEqual(ideas.map(() => true));
		for (const alt of await photos.evaluateAll((all) =>
			all.map((image) => image.getAttribute('alt'))
		)) {
			expect(alt?.trim()).toBeTruthy();
		}
	});

	test('an idea’s page shows its photographs with their credits', async ({ page }) => {
		const errors = recordErrors(page);
		await page.goto('/ideas', { waitUntil: 'networkidle' });
		await page.locator('main article h2 a').first().click();
		await expect(page).toHaveURL(new RegExp(`${ideas.join('|')}$`));

		await expect(page.locator('article header .piece-label')).toContainText('Idea ·');
		const figures = page.locator('article figure');
		await expect(figures.first().locator('figcaption')).toContainText(' · ');
		for (const figure of await figures.all()) await figure.scrollIntoViewIfNeeded();
		expect(await loaded(figures.locator('img'))).not.toContain(false);
		expect(errors).toEqual([]);
	});
});
