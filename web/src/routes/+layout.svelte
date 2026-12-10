<script lang="ts">
	// The frame around every page: site-wide styles, fonts and icon, the
	// masthead with the light/dark switch and navigation (and on the home page,
	// the typed title), the page itself, and a footer naming the source.
	import '@fontsource-variable/inter';
	import '@fontsource-variable/source-serif-4';
	import '../app.css';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import favicon from '#lib/assets/favicon.svg';
	import Tagline from '#lib/components/listings/Tagline.svelte';
	import TrackerTrail from '#lib/components/TrackerTrail.svelte';
	import { formatDate } from '#lib/text/format.ts';
	import { messages as m } from '#lib/text/messages.ts';
	import { isTrackerPage } from '#lib/trackers.ts';
	import type { LayoutProps } from './$types';

	let { data, children }: LayoutProps = $props();

	const builtOn = $derived(formatDate(data.build.builtAt));

	// Each section opens its listing page, and is marked as the current one on
	// that page and on every page within it. "Ideas" joins them once the first
	// idea is written.
	const within = (address: string) => (pathname: string) =>
		pathname === address || pathname.startsWith(`${address}/`);
	const ideas = { label: m.nav.ideas, href: resolve('/ideas'), current: within('/ideas') };
	const sections = $derived([
		{ label: m.nav.stories, href: resolve('/stories'), current: within('/stories') },
		...(data.hasIdeas ? [ideas] : []),
		{ label: m.nav.claims, href: resolve('/claims'), current: within('/claims') },
		{ label: m.nav.trackers, href: resolve('/trackers'), current: isTrackerPage },
		{ label: m.nav.about, href: resolve('/about'), current: within('/about') }
	]);
	const onHome = $derived(page.url.pathname === '/');
</script>

<svelte:head>
	<link rel="icon" href={favicon} />
	<!-- The page's official full address, for search engines. -->
	<link rel="canonical" href={data.siteUrl + page.url.pathname} />
</svelte:head>

<a class="skip-link" href="#main">{m.skipToContent}</a>

<header>
	<div class="top">
		<!-- Works through static/theme.js, so it also works on pages with no other script. -->
		<button type="button" class="mode-switch" data-mode-switch>
			<span class="to-light">
				<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
					<circle cx="12" cy="12" r="4.5" />
					<path
						d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"
					/>
				</svg>
				{m.switchToLight}
			</span>
			<span class="to-dark">
				<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
					<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z" />
				</svg>
				{m.switchToDark}
			</span>
		</button>
	</div>

	<a class="site-name" href={resolve('/')}>{m.siteName}</a>
	{#if onHome}
		<Tagline title={m.tagline.title} subtitle={m.tagline.subtitle} />
	{/if}

	<nav aria-label={m.mainNavigation}>
		<ul>
			{#each sections as section (section.href)}
				<li>
					<a
						href={section.href}
						aria-current={page.url.pathname === section.href
							? 'page'
							: section.current(page.url.pathname)
								? 'true'
								: undefined}>{section.label}</a
					>
				</li>
			{/each}
		</ul>
	</nav>
</header>

<main id="main">
	<!-- On tracker pages: the way back to the trackers, and how fresh the figures are. -->
	<TrackerTrail pathname={page.url.pathname} builtAt={data.build.builtAt} />
	{@render children()}
</main>

<footer>
	<p>
		{m.source} ·
		<!-- A resolved page address, with the anchor of its sources section added. -->
		<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
		<a href={`${resolve('/about')}#sources`}>{m.sourceTables}</a> ·
		{m.dataBuilt}
		{builtOn}
	</p>
	<p>
		<!-- An external link, not a page of this site. -->
		<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
		<a href={m.licenceUrl}>{m.licence}</a> ·
		<a href={resolve('/privacy')}>{m.privacy}</a>
	</p>
</footer>

<style>
	.skip-link {
		position: absolute;
		left: var(--space-s);
		top: -3rem;
		padding: var(--space-s);
		background: var(--color-background);
	}

	.skip-link:focus {
		top: var(--space-s);
	}

	header,
	main,
	footer {
		max-width: var(--page-width);
		margin: 0 auto;
		padding: 0 var(--space-m);
	}

	header {
		text-align: center;
	}

	.top {
		display: flex;
		justify-content: flex-end;
		padding: var(--space-s) 0;
	}

	.mode-switch {
		display: inline-flex;
		align-items: center;
		padding: var(--space-xs) var(--space-m);
		border: 1px solid var(--color-border);
		border-radius: 999px;
		background: transparent;
		font-size: 0.875rem;
		cursor: pointer;
	}

	.mode-switch span {
		display: inline-flex;
		align-items: center;
		gap: var(--space-s);
	}

	.mode-switch svg {
		fill: none;
		stroke: currentColor;
		stroke-width: 2;
		stroke-linecap: round;
		stroke-linejoin: round;
	}

	/* The switch names the mode it switches to. Without a script it cannot
	   work, so it is hidden (theme.js always sets data-theme). */
	:global(:root:not([data-theme])) .mode-switch,
	:global(:root[data-theme='dark']) .to-dark,
	:global(:root[data-theme='light']) .to-light {
		display: none;
	}

	.site-name {
		display: inline-block;
		margin-top: var(--space-s);
		font-family: var(--font-serif);
		font-size: clamp(2.25rem, 6vw, 3.5rem);
		font-weight: 600;
		line-height: 1;
		letter-spacing: -0.01em;
		color: var(--color-text);
		text-decoration: none;
	}

	nav {
		margin-top: var(--space-m);
		border-bottom: 1px solid var(--color-text);
	}

	nav ul {
		display: flex;
		flex-wrap: wrap;
		justify-content: center;
		gap: var(--space-s) clamp(1rem, 3vw, 2.5rem);
		margin: 0;
		padding: var(--space-m) 0;
		list-style: none;
	}

	nav a {
		color: var(--color-text);
		font-size: 0.9375rem;
		font-weight: 700;
		text-decoration: none;
	}

	nav a:hover,
	nav [aria-current] {
		text-decoration: underline;
		text-decoration-color: var(--color-accent);
		text-decoration-thickness: 2px;
		text-underline-offset: 0.4em;
	}

	main {
		padding-top: var(--space-m);
		padding-bottom: var(--space-xl);
	}

	footer {
		border-top: 1px solid var(--color-rule);
		padding-top: var(--space-m);
		padding-bottom: var(--space-l);
		color: var(--color-muted);
		font-size: 0.875rem;
	}
</style>
