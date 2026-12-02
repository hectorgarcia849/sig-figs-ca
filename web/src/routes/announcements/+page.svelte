<script lang="ts">
	// Government announcements: Government of Canada news releases and
	// backgrounders, one month at a time, newest first.
	//
	//     month, type and department pickers
	//     how many announcements are shown
	//     the announcements, by day: title (linking to Canada.ca), type, departments
	//     the source and its terms
	//
	// Citations only: titles and links, never an announcement's text (see
	// docs/PLAN.md, "News and citations"). The newest month is built into the
	// page; another month is loaded when chosen. The choices live in the
	// address, like Ridings: read once the page opens, rewritten whenever one changes.
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import Switches from '#lib/components/controls/Switches.svelte';
	import { formatCount, formatDate, formatMonth } from '#lib/i18n/format.ts';
	import { messages } from '#lib/i18n/index.ts';
	import {
		DEFAULT_VIEW,
		NEWS_TYPES,
		announcementViewQuery,
		byDay,
		departmentsIn,
		passesFilters,
		readAnnouncementView,
		type Announcement,
		type AnnouncementView
	} from '#lib/model/announcements.ts';
	import type { NewsType } from '#lib/model/types.ts';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const m = $derived(messages(data.lang));
	const text = $derived(m.announcementsPage);

	// The news source, for the credit line and its terms.
	const source = $derived(data.sources.find((each) => each.source_id === 'canada_news'));

	// --- The choices --------------------------------------------------------------

	// Built with nothing chosen; the address's choices replace it once the page
	// opens (an address's query cannot be read while pages are built ahead of time).
	let view: AnnouncementView = $state({ ...DEFAULT_VIEW });
	let addressRead = $state(false);

	onMount(() => {
		view = readAnnouncementView(
			new URLSearchParams(location.search),
			data.months.map((each) => each.month)
		);
		addressRead = true;
	});

	// Keep the address in step with the choices, without reloading the page or
	// adding a history entry for every change.
	$effect(() => {
		if (!addressRead) return;
		const query = announcementViewQuery(view);
		if (location.search === (query ? `?${query}` : '')) return;
		const address =
			resolve('/[lang=lang]/announcements', { lang: data.lang }) + (query ? `?${query}` : '');
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved above, plus the query
		goto(address, { replace: true, shallow: true });
	});

	/** Choose a month: the newest one is kept out of the address. */
	function chooseMonth(month: string) {
		view = { ...view, month: month === data.newestMonth ? null : month };
	}

	// --- The months' announcements, the newest built in, others loaded ------------

	const shownMonth = $derived(view.month ?? data.newestMonth);

	// Months loaded so far, beyond the newest one.
	let loaded: Record<string, Announcement[]> = $state({});
	let failed: Record<string, boolean> = $state({});

	$effect(() => {
		const month = shownMonth;
		if (!month || month === data.newestMonth || loaded[month] || failed[month]) return;
		fetch(resolve('/data/announcements/[month].json', { month }))
			.then((response) => {
				if (!response.ok) throw new Error(`${response.status} for ${month}`);
				return response.json() as Promise<Announcement[]>;
			})
			.then((announcements) => (loaded[month] = announcements))
			.catch(() => (failed[month] = true));
	});

	const monthAnnouncements = $derived(
		shownMonth === data.newestMonth
			? data.newestAnnouncements
			: shownMonth
				? (loaded[shownMonth] ?? null)
				: []
	);

	// --- What is shown ------------------------------------------------------------

	// The month's departments, plus the chosen one if this month has none from it,
	// so the picker always shows the choice.
	const departments = $derived.by(() => {
		const names = departmentsIn(monthAnnouncements ?? [], data.lang);
		return view.department && !names.includes(view.department)
			? [view.department, ...names]
			: names;
	});
	const shown = $derived((monthAnnouncements ?? []).filter((each) => passesFilters(each, view)));
	const days = $derived(byDay(shown));
	const monthName = $derived(shownMonth ? formatMonth(shownMonth, data.lang) : '');
	const total = $derived(monthAnnouncements?.length ?? 0);
	const countLine = $derived(
		shown.length === total
			? text.monthCount(monthName, formatCount(total, data.lang), total)
			: text.shownCount(
					formatCount(shown.length, data.lang),
					formatCount(total, data.lang),
					monthName
				)
	);

	const typeName = (type: NewsType) => text.typeNames[type];
</script>

<svelte:head>
	<title>{m.announcementsTitle} | {m.siteName}</title>
	<meta name="description" content={text.intro} />
</svelte:head>

<h1>{m.announcementsTitle}</h1>
<p class="intro">{text.intro}</p>
<p class="note">{text.citationNote}</p>
{#if text.languageNote}
	<p class="note">{text.languageNote}</p>
{/if}

{#if data.months.length === 0}
	<p class="status">{text.none}</p>
{:else}
	<Switches>
		<div class="pickers">
			<label>
				<span>{text.month}</span>
				<select value={shownMonth} onchange={(event) => chooseMonth(event.currentTarget.value)}>
					{#each data.months as each (each.month)}
						<option value={each.month}>
							{formatMonth(each.month, data.lang)} ({formatCount(each.count, data.lang)})
						</option>
					{/each}
				</select>
			</label>
			<label>
				<span>{text.type}</span>
				<select
					value={view.type ?? ''}
					onchange={(event) =>
						(view = {
							...view,
							type: (event.currentTarget.value || null) as NewsType | null
						})}
				>
					<option value="">{text.allTypes}</option>
					{#each NEWS_TYPES as type (type)}
						<option value={type}>{text.typeOptions[type]}</option>
					{/each}
				</select>
			</label>
			<label>
				<span>{text.department}</span>
				<select
					value={view.department ?? ''}
					onchange={(event) => (view = { ...view, department: event.currentTarget.value || null })}
				>
					<option value="">{text.allDepartments}</option>
					{#each departments as name (name)}
						<option value={name}>{name}</option>
					{/each}
				</select>
			</label>
		</div>
	</Switches>

	{#if monthAnnouncements === null}
		<p class="status" role="status">
			{shownMonth && failed[shownMonth] ? text.loadFailed : text.loading}
		</p>
	{:else}
		<p class="count" role="status">{countLine}</p>
		{#if shown.length === 0}
			<p class="status">
				{text.noneMatch}
				<button type="button" onclick={() => (view = { ...view, type: null, department: null })}
					>{text.clearChoices}</button
				>
			</p>
		{/if}
		{#each days as day (day.day)}
			<section>
				<h2>{formatDate(day.day, data.lang)}</h2>
				<ul>
					{#each day.announcements as announcement (announcement.link)}
						<li>
							<!-- A link to the announcement on Canada.ca, not a page of this site. -->
							<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
							<a href={announcement.link} lang={announcement.language}>{announcement.title}</a>
							<p class="details">
								{typeName(announcement.type)} ·
								{announcement.departments.length > 0
									? announcement.departments.join('; ')
									: text.departmentUnknown}
								{#if announcement.language !== data.lang && announcement.otherLanguageLink}
									·
									<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
									<a href={announcement.otherLanguageLink} hreflang={data.lang}
										>{text.otherLanguageVersion}</a
									>
								{/if}
							</p>
						</li>
					{/each}
				</ul>
			</section>
		{/each}
	{/if}
{/if}

<p class="source">
	{text.source}
	{#if source}
		<!-- An external link, not a page of this site. -->
		<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
		<a href={source.licence_url}>{text.terms}</a>
	{/if}
</p>

<style>
	.intro {
		max-width: 48rem;
		font-size: 1.125rem;
	}

	.note,
	.count,
	.details,
	.source {
		color: var(--color-muted);
	}

	.note {
		max-width: 48rem;
	}

	.pickers {
		display: flex;
		flex-wrap: wrap;
		gap: var(--space-m);
	}

	.pickers label {
		min-width: 0;
	}

	.pickers label span {
		display: block;
		font-weight: bold;
	}

	select {
		min-height: 2.25rem;
		max-width: 100%;
		font: inherit;
	}

	.status {
		padding: var(--space-m);
		background: var(--color-surface);
		border: 1px solid var(--color-border);
		border-radius: var(--radius);
	}

	.status button {
		margin-left: var(--space-s);
		font: inherit;
	}

	h2 {
		margin: var(--space-l) 0 var(--space-xs);
		font-size: 1.125rem;
	}

	ul {
		list-style: none;
		margin: 0;
		padding: 0;
		max-width: 48rem;
	}

	li {
		padding: var(--space-s) 0;
		border-bottom: 1px solid var(--color-border);
	}

	.details {
		margin: var(--space-xs) 0 0;
		font-size: 0.875rem;
	}

	.source {
		margin-top: var(--space-l);
		font-size: 0.875rem;
	}
</style>
