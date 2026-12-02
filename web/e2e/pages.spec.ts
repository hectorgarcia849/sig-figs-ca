/**
 * Every page in the sitemap: it loads, has no errors (a blocked script shows
 * up as one), has no serious accessibility problems in dark or light mode,
 * and names its own address as the canonical one.
 */
import { expect, test } from '@playwright/test';
import { blockingAccessibilityProblems, recordErrors, sitemapAddresses } from './helpers.ts';

const ADDRESSES = sitemapAddresses();

test('the sitemap lists the home page and every other page', () => {
	expect(ADDRESSES).toContain('/');
	expect(ADDRESSES.length).toBeGreaterThan(25);
});

for (const address of ADDRESSES) {
	test(`${address}`, async ({ page }) => {
		const errors = recordErrors(page);
		const response = await page.goto(address, { waitUntil: 'networkidle' });
		expect(response?.status()).toBe(200);

		// Dark is the default; then the same checks with the light colours.
		await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
		expect(await blockingAccessibilityProblems(page)).toEqual([]);
		await page.evaluate(() => (document.documentElement.dataset.theme = 'light'));
		// Let colours that fade (such as a story's step cards) reach the light ones.
		// Only fades: a blinking cursor never finishes.
		await page.evaluate(() =>
			Promise.all(
				document
					.getAnimations()
					.filter((animation) => animation instanceof CSSTransition)
					.map((animation) => animation.finished.catch(() => undefined))
			)
		);
		expect(await blockingAccessibilityProblems(page)).toEqual([]);

		await expect(page.locator('html')).toHaveAttribute('lang', 'en');
		await expect(page.locator('link[rel="canonical"]')).toHaveAttribute(
			'href',
			new RegExp(`${address}$`)
		);

		expect(errors).toEqual([]);
	});
}
