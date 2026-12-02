// One story, from src/content/stories/<slug>/. Its details come from the
// checked list of pieces; its Markdown is loaded by +page.ts.
import { error } from '@sveltejs/kit';
import { piecesOf } from '#lib/server/pieces.ts';
import type { EntryGenerator, PageServerLoad } from './$types';

// Every address to build: one per story.
export const entries: EntryGenerator = () => piecesOf('stories').map(({ slug }) => ({ slug }));

export const load: PageServerLoad = ({ params }) => {
	const story = piecesOf('stories').find((each) => each.slug === params.slug);
	if (!story) error(404, `No story at ${params.slug}`);
	return { story };
};
