// The story's Markdown, as a component (made by mdsvex while the site is built).
import type { Component } from 'svelte';
import type { PageLoad } from './$types';

const BODIES = import.meta.glob<{ default: Component }>('/src/content/stories/*/index.md');

export const load: PageLoad = async ({ data }) => {
	const body = await BODIES[`/src/content/stories/${data.story.slug}/index.md`]();
	return { ...data, Body: body.default };
};
