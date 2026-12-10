/**
 * The home page and the navigation: the sections, the typed title, and the
 * stories, claims and trackers the home page leads to.
 */
import { expect, test } from '@playwright/test';
import { ideaAddresses, recordErrors } from './helpers.ts';

// Ideas joins the sections once the first idea is written.
const SECTIONS = [
	'Stories',
	...(ideaAddresses().length > 0 ? ['Ideas'] : []),
	'Claims',
	'Trackers',
	'About'
];

test('the navigation lists the sections, with Ideas once there are some', async ({ page }) => {
	await page.goto('/');
	const nav = page.getByRole('navigation', { name: 'Main navigation' });
	await expect(nav.getByRole('link')).toHaveText(SECTIONS);
});

test('a tracker page marks Trackers as the current section', async ({ page }) => {
	await page.goto('/governments/on');
	const nav = page.getByRole('navigation', { name: 'Main navigation' });
	await expect(nav.getByRole('link', { name: 'Trackers' })).toHaveAttribute('aria-current', 'true');
	await page.goto('/trackers');
	await expect(nav.getByRole('link', { name: 'Trackers' })).toHaveAttribute('aria-current', 'page');
});

test('a tracker page shows the way back and how fresh its figures are', async ({ page }) => {
	await page.goto('/governments/on');
	const trail = page.getByRole('navigation', { name: 'Where you are' });
	await expect(trail.getByRole('link')).toHaveText(['Trackers', 'Governments']);
	await expect(page.locator('.trail .updated')).toContainText('Data built');

	await page.goto('/governments');
	await expect(trail.getByRole('link')).toHaveText(['Trackers']);

	// Ridings are updated by elections, not Statistics Canada builds.
	await page.goto('/ridings');
	await expect(page.locator('.trail .updated')).toHaveText('Updated after each election');
});

test('the home page leads to the stories, claims and trackers', async ({ page }) => {
	const errors = recordErrors(page);
	await page.goto('/', { waitUntil: 'networkidle' });

	// Screen readers get the whole title at once, while it types in on screen.
	await expect(page.getByRole('heading', { level: 1 })).toHaveAccessibleName(
		'Canada’s public money, in context'
	);
	// On screen, the title and subtitle finish typing within a few seconds.
	await expect(page.locator('h1 .to-come')).toHaveText('');
	await expect(page.locator('.subtitle .to-come')).toHaveText('');
	await expect(
		page.getByRole('link', { name: 'Seventeen years of public spending, per person' })
	).toHaveAttribute('href', '/stories/seventeen-years-of-spending');
	const claims = page.getByRole('complementary', { name: 'Claims ›' });
	await expect(claims.getByRole('article')).toHaveCount(3);
	const trackers = page.getByRole('region', { name: 'Trackers ›' });
	await expect(trackers.getByRole('listitem')).toHaveCount(6);
	await trackers.getByRole('link', { name: 'Where the money goes' }).click();
	await expect(page).toHaveURL(/\/where-the-money-goes$/);
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('Where the money goes');

	expect(errors).toEqual([]);
});

test('each tracker tile previews its tracker, described in words', async ({ page }) => {
	await page.goto('/trackers', { waitUntil: 'networkidle' });
	const previews = page.locator('main [role="img"]');
	// Every tracker but Announcements, whose picture is still to come.
	await expect(previews).toHaveCount(5);
	for (const label of await previews.evaluateAll((all) => all.map((each) => each.ariaLabel))) {
		expect(label?.trim()).toBeTruthy();
	}
	await expect(page.locator('main svg.map path')).not.toHaveCount(0);
});

test('the title is there in full without JavaScript', async ({ browser }) => {
	const context = await browser.newContext({ javaScriptEnabled: false });
	const page = await context.newPage();
	await page.goto('/');
	const typed = page.locator('h1 [aria-hidden="true"]');
	await expect(typed).toHaveText('Canada’s public money, in context');
	await expect(typed.locator('span').last()).toBeVisible();
	await context.close();
});
