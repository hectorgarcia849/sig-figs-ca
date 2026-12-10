// The idea's Markdown, as a component (made by mdsvex while the site is built).
import type { Component } from 'svelte';
import type { PageLoad } from './$types';

const BODIES = import.meta.glob<{ default: Component }>('/src/content/ideas/*/index.md');

export const load: PageLoad = async ({ data }) => {
	const body = await BODIES[`/src/content/ideas/${data.idea.slug}/index.md`]();
	return { ...data, Body: body.default };
};
