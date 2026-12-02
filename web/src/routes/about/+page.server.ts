// About: every table behind the figures, for the sources list.
import { readMeta } from '#lib/server/data.ts';
import type { PageServerLoad } from './$types';

export const load: PageServerLoad = () => ({ sources: readMeta().sources });
