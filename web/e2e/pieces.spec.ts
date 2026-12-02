/**
 * Stories and claims: the scrolling chart follows the step being read, and a
 * claim's page gives its verdict.
 */
import { expect, test } from '@playwright/test';
import { recordErrors } from './helpers.ts';

const STORY = '/stories/seventeen-years-of-spending';
const CLAIM = '/claims/health-spending-fell-in-the-pandemic';

test('a story’s chart changes as the reader scrolls through its steps', async ({ page }) => {
	const errors = recordErrors(page);
	await page.goto(STORY, { waitUntil: 'networkidle' });
	const key = page.locator('.graphic .key');

	// The first step shows the total alone.
	await expect(page.locator('[data-step="0"]')).toHaveClass(/active/);
	await expect(key).toHaveText('Total');

	// The third step shows the groups, with two in colour.
	await page
		.locator('[data-step="2"]')
		.evaluate((step) => step.scrollIntoView({ block: 'center' }));
	await expect(page.locator('[data-step="2"]')).toHaveClass(/active/);
	await expect(key).toContainText('Social protection');
	await expect(page.locator('[data-step="0"]')).not.toHaveClass(/active/);

	expect(errors).toEqual([]);
});

test('every step can be read without JavaScript', async ({ browser }) => {
	const context = await browser.newContext({ javaScriptEnabled: false });
	const page = await context.newPage();
	await page.goto(STORY);
	await expect(page.locator('[data-step]')).toHaveCount(6);
	await expect(page.locator('.graphic svg')).toBeVisible();
	await context.close();
});

test('a claim’s page gives the verdict and its sources', async ({ page }) => {
	await page.goto(CLAIM);
	await expect(page.getByRole('heading', { level: 1 })).toContainText('Health spending fell');
	await expect(page.locator('.answer strong')).toHaveText('No.');
	await expect(page.getByRole('heading', { name: 'Sources' })).toBeVisible();
});
