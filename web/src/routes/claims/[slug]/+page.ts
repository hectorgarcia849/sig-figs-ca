// The claim's full response, as a component (made by mdsvex while the site is built).
import type { Component } from 'svelte';
import type { PageLoad } from './$types';

const BODIES = import.meta.glob<{ default: Component }>('/src/content/claims/*/index.md');

export const load: PageLoad = async ({ data }) => {
	const body = await BODIES[`/src/content/claims/${data.claim.slug}/index.md`]();
	return { ...data, Body: body.default };
};
