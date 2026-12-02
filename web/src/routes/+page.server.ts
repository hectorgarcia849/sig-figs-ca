// Home: the newest stories, the newest claims, and the trackers with their previews.
import { piecesOf } from '#lib/server/pieces.ts';
import { trackerPreviews } from '#lib/server/previews.ts';
import type { PageServerLoad } from './$types';

// How many of the newest the home page shows; /stories and /claims list them all.
// Change these to show more or fewer.
const HOME_STORIES_AND_IDEAS = 5; // together, once ideas are written: they share the main column
const HOME_CLAIMS = 5;

export const load: PageServerLoad = () => ({
	stories: piecesOf('stories').slice(0, HOME_STORIES_AND_IDEAS),
	claims: piecesOf('claims').slice(0, HOME_CLAIMS),
	previews: trackerPreviews()
});
