// One claim, from src/content/claims/<slug>/. Its details come from the
// checked list of pieces; its Markdown is loaded by +page.ts.
import { error } from '@sveltejs/kit';
import { piecesOf } from '#lib/server/pieces.ts';
import type { EntryGenerator, PageServerLoad } from './$types';

// Every address to build: one per claim.
export const entries: EntryGenerator = () => piecesOf('claims').map(({ slug }) => ({ slug }));

export const load: PageServerLoad = ({ params }) => {
	const claim = piecesOf('claims').find((each) => each.slug === params.slug);
	if (!claim) error(404, `No claim at ${params.slug}`);
	return { claim };
};
