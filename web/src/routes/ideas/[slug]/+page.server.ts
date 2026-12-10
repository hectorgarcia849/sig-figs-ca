// One idea, from src/content/ideas/<slug>/. Its details come from the checked
// list of pieces; its Markdown is loaded by +page.ts.
import { error } from '@sveltejs/kit';
import { piecesOf } from '#lib/server/pieces.ts';
import type { EntryGenerator, PageServerLoad } from './$types';

// Every address to build: one per idea.
export const entries: EntryGenerator = () => piecesOf('ideas').map(({ slug }) => ({ slug }));

export const load: PageServerLoad = ({ params }) => {
	const idea = piecesOf('ideas').find((each) => each.slug === params.slug);
	if (!idea) error(404, `No idea at ${params.slug}`);
	return { idea };
};
