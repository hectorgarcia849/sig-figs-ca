// Every story, newest first.
import { piecesOf } from '#lib/server/pieces.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = () => ({ stories: piecesOf('stories') });
