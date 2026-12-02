// The trackers, each with its preview.
import { trackerPreviews } from '#lib/server/previews.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = () => ({ previews: trackerPreviews() });
