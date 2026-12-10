// Home: the newest stories and ideas, the newest claims, and the trackers with their previews.
import { piecesOf, storiesAndIdeas } from '#lib/server/pieces.ts';
import { trackerPreviews } from '#lib/server/previews.ts';
import type { PageServerLoad } from './$types';

// How many of the newest the home page shows; /stories and /claims list them all.
// Change these to show more or fewer.
const HOME_STORIES_AND_IDEAS = 5; // together: they share the main column
const HOME_CLAIMS = 5;

export const load: PageServerLoad = () => ({
	rows: storiesAndIdeas().slice(0, HOME_STORIES_AND_IDEAS),
	claims: piecesOf('claims').slice(0, HOME_CLAIMS),
	previews: trackerPreviews()
});
