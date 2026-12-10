/**
 * Every story, idea and claim in src/content/, read while the site is built.
 *
 * Each piece is checked first (see pieces/checks.ts). If any has a problem,
 * reading them fails with every problem listed, which stops the build.
 */
import {
	checkPiece,
	PIECE_TYPES,
	readSources,
	type PieceSource,
	type PieceType
} from '#lib/pieces/checks.ts';
import type { Verdict } from '#lib/pieces/verdicts.ts';

// Each piece's header (mdsvex calls it "metadata"), its Markdown as written,
// and the names of the files beside it.
const HEADERS = import.meta.glob<Record<string, unknown>>('/src/content/*/*/index.md', {
	eager: true,
	import: 'metadata'
});
const BODIES = import.meta.glob<string>('/src/content/*/*/index.md', {
	eager: true,
	query: '?raw',
	import: 'default'
});
const DATA_FILES = Object.keys(import.meta.glob('/src/content/*/*/data/*'));
// The CSVs themselves, for the pictures on the home and listing pages.
const CSV_TEXT = import.meta.glob<string>('/src/content/*/*/data/*.csv', {
	eager: true,
	query: '?raw',
	import: 'default'
});
// Each image's address on the built site, e.g. for an idea's picture.
const IMAGE_URLS = import.meta.glob<string>('/src/content/*/*/images/*', {
	eager: true,
	query: '?url',
	import: 'default'
});
const IMAGE_FILES = Object.keys(IMAGE_URLS);

const PIECE_PATH = /^\/src\/content\/([^/]+)\/([^/]+)\/index\.md$/;
// A date written in a header, as mdsvex hands it over: midnight UTC on that day.
const MIDNIGHT_TIMESTAMP = /^\d{4}-\d{2}-\d{2}T00:00:00(\.000)?Z$/;

interface Common {
	slug: string;
	address: string; // e.g. /stories/seventeen-years-of-spending
	date: string; // YYYY-MM-DD
	sources: PieceSource[];
}

export interface Story extends Common {
	type: 'stories';
	title: string;
	summary: string;
	dataNote: string; // where the frozen figures came from
	picture: { data: string; alt: string; csv: string }; // the home-page chart, and its figures
}

export interface Idea extends Common {
	type: 'ideas';
	title: string;
	summary: string;
	// The home-page photograph: its file in images/, and its address on the built site.
	picture: { image: string; src: string; alt: string; credit: string; licence: string };
}

export interface Claim extends Common {
	type: 'claims';
	claim: string; // the claim, paraphrased
	verdict: Verdict;
	short: string; // the short answer shown on the home page
	seen: string; // where it was seen, e.g. "Social media, November 2026"
}

export type Piece = Story | Idea | Claim;

/** Every piece, checked, newest first. Throws if any piece has a problem. */
export function allPieces(): Piece[] {
	const pieces: Piece[] = [];
	const problems: string[] = [];

	for (const [path, rawHeader] of Object.entries(HEADERS)) {
		const match = PIECE_PATH.exec(path);
		const type = match?.[1] as PieceType;
		if (!match || !PIECE_TYPES.includes(type)) {
			problems.push(`${path}: pieces live in src/content/stories, ideas or claims.`);
			continue;
		}
		const slug = match[2];
		const header = asWritten(rawHeader ?? {});
		const folder = `/src/content/${type}/${slug}/`;
		const found = checkPiece({
			type,
			slug,
			header,
			body: BODIES[path],
			dataFiles: filesIn(DATA_FILES, `${folder}data/`),
			imageFiles: filesIn(IMAGE_FILES, `${folder}images/`)
		});
		problems.push(...found);
		if (found.length === 0) pieces.push(toPiece(type, slug, header));
	}

	if (problems.length > 0) {
		throw new Error(`Some stories, ideas or claims need fixing:\n  ${problems.join('\n  ')}`);
	}
	return pieces.sort((a, b) => b.date.localeCompare(a.date) || a.slug.localeCompare(b.slug));
}

/** The stories and ideas together, newest first: they share the home page's main column. */
export function storiesAndIdeas(): (Story | Idea)[] {
	return allPieces().filter(
		(piece): piece is Story | Idea => piece.type === 'stories' || piece.type === 'ideas'
	);
}

/** The pieces of one type, newest first. */
export function piecesOf<Type extends PieceType>(type: Type): Extract<Piece, { type: Type }>[] {
	return allPieces().filter(
		(piece): piece is Extract<Piece, { type: Type }> => piece.type === type
	);
}

function toPiece(type: PieceType, slug: string, header: Record<string, unknown>): Piece {
	const common: Common = {
		slug,
		address: `/${type}/${slug}`,
		date: header.date as string,
		sources: readSources(header.sources, () => {})
	};
	switch (type) {
		case 'stories':
			return {
				...common,
				type,
				title: header.title as string,
				summary: header.summary as string,
				dataNote: header.data_note as string,
				picture: storyPicture(slug, header.picture as { data: string; alt: string })
			};
		case 'ideas':
			return {
				...common,
				type,
				title: header.title as string,
				summary: header.summary as string,
				picture: ideaPicture(slug, header.picture as Omit<Idea['picture'], 'src'>)
			};
		case 'claims':
			return {
				...common,
				type,
				claim: header.claim as string,
				verdict: header.verdict as Verdict,
				short: header.short as string,
				seen: header.seen as string
			};
	}
}

/** A story's home-page picture, with its CSV read (the checks made sure it exists). */
function storyPicture(slug: string, picture: { data: string; alt: string }): Story['picture'] {
	return { ...picture, csv: CSV_TEXT[`/src/content/stories/${slug}/data/${picture.data}`] ?? '' };
}

/** An idea's home-page photograph, with its address (the checks made sure it exists). */
function ideaPicture(slug: string, picture: Omit<Idea['picture'], 'src'>): Idea['picture'] {
	return { ...picture, src: IMAGE_URLS[`/src/content/ideas/${slug}/images/${picture.image}`] };
}

/**
 * The header as written, undoing two YAML surprises: an unquoted date is read
 * as a date and time (made YYYY-MM-DD text again), and an unquoted
 * `verdict: true` as a yes/no value (made the verdict "true" again).
 */
function asWritten(header: Record<string, unknown>): Record<string, unknown> {
	return Object.fromEntries(
		Object.entries(header).map(([key, value]) => {
			// mdsvex hands dates over as text such as "2026-12-02T00:00:00.000Z".
			if (value instanceof Date) return [key, value.toISOString().slice(0, 10)];
			if (typeof value === 'string' && MIDNIGHT_TIMESTAMP.test(value)) {
				return [key, value.slice(0, 10)];
			}
			if (key === 'verdict' && value === true) return [key, 'true'];
			return [key, value];
		})
	);
}

function filesIn(paths: string[], folder: string): string[] {
	return paths.filter((path) => path.startsWith(folder)).map((path) => path.slice(folder.length));
}
