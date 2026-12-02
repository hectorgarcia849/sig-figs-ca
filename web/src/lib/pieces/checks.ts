/**
 * The checks every story, idea and claim must pass before the site builds.
 *
 * A piece is a folder in src/content/<type>/<slug>/ with an index.md (its
 * Markdown, with details in the header) and optional data/ and images/
 * folders. If any piece has a problem, the build stops and lists them all,
 * so nothing is published with a chart that names no source or a photo with
 * no credit.
 */
import { isVerdict } from './verdicts.ts';

export const PIECE_TYPES = ['stories', 'ideas', 'claims'] as const;
export type PieceType = (typeof PIECE_TYPES)[number];

/** Where a piece's figures or words come from, listed once in its header. */
export interface PieceSource {
	id: string; // what charts call it, e.g. "statcan-10-10-0005"
	name: string; // as shown to readers
	url: string;
}

/** Everything a check needs to know about one piece. */
export interface PieceFiles {
	type: PieceType;
	slug: string;
	header: Record<string, unknown>; // the Markdown header, dates already written as YYYY-MM-DD
	body: string; // the Markdown file as written
	dataFiles: string[]; // names in data/, e.g. "spending-per-person.csv"
	imageFiles: string[]; // names in images/
}

// A claim's short answer is shown on the home page, so it must stay short.
export const SHORT_ANSWER_MAX_LENGTH = 200;

// Components that draw a chart: each must name its source.
const CHART_TAGS = ['Scrolly', 'StackedArea'];
// Components that show a photograph: each needs these, not empty.
const PHOTO_TAG = 'Photo';
const PHOTO_ATTRIBUTES = ['alt', 'credit', 'licence'];

// The text fields each type's header must fill in.
const REQUIRED_TEXT: Record<PieceType, string[]> = {
	stories: ['title', 'summary', 'data_note'],
	ideas: ['title', 'summary'],
	claims: ['claim', 'short', 'seen']
};

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const SLUG = /^[a-z0-9]+(-[a-z0-9]+)*$/;

/** Every problem with one piece, each as a sentence naming the piece. */
export function checkPiece(piece: PieceFiles): string[] {
	const problems: string[] = [];
	const say = (problem: string) => problems.push(`${piece.type}/${piece.slug}: ${problem}`);
	const { header } = piece;

	if (!SLUG.test(piece.slug)) say('the folder name must be lower case words joined by dashes.');

	for (const field of REQUIRED_TEXT[piece.type]) {
		if (!isText(header[field])) say(`the header needs "${field}".`);
	}
	if (typeof header.date !== 'string' || !DATE.test(header.date)) {
		say('the header needs "date", written as YYYY-MM-DD.');
	}

	const sources = readSources(header.sources, say);
	if (piece.type !== 'ideas' && sources.length === 0) {
		say('the header must list at least one source.');
	}

	if (piece.type === 'stories') checkChartPicture(header.picture, piece.dataFiles, say);
	if (piece.type === 'ideas') checkPhotoPicture(header.picture, piece.imageFiles, say);
	if (piece.type === 'claims') {
		if (!isVerdict(header.verdict)) {
			say('"verdict" must be one of the listed verdicts, or { custom: "your wording" }.');
		}
		if (isText(header.short) && header.short.length > SHORT_ANSWER_MAX_LENGTH) {
			say(`"short" is ${header.short.length} characters; keep it to ${SHORT_ANSWER_MAX_LENGTH}.`);
		}
	}

	const sourceIds = new Set(sources.map((source) => source.id));
	for (const tag of tagsIn(piece.body, CHART_TAGS)) {
		const source = tag.attributes.source;
		if (!source) say(`a <${tag.name}> chart does not name its source.`);
		else if (!sourceIds.has(source))
			say(`a <${tag.name}> chart names "${source}", which is not in "sources".`);
	}
	for (const tag of tagsIn(piece.body, [PHOTO_TAG])) {
		for (const attribute of PHOTO_ATTRIBUTES) {
			if (!tag.attributes[attribute]?.trim()) say(`a <Photo> has no ${attribute}.`);
		}
	}

	return problems;
}

/** The sources listed in a header, reporting any that are incomplete. */
export function readSources(value: unknown, say: (problem: string) => void): PieceSource[] {
	if (value === undefined) return [];
	if (!Array.isArray(value)) {
		say('"sources" must be a list.');
		return [];
	}
	return value.flatMap((source, index) => {
		const { id, name, url } = (source ?? {}) as Record<string, unknown>;
		if (!isText(id) || !isText(name) || !isText(url) || !url.startsWith('https://')) {
			say(`source ${index + 1} needs an id, a name and an https:// url.`);
			return [];
		}
		return [{ id, name, url }];
	});
}

function checkChartPicture(value: unknown, dataFiles: string[], say: (problem: string) => void) {
	const picture = (value ?? {}) as Record<string, unknown>;
	if (
		!isText(picture.data) ||
		!picture.data.endsWith('.csv') ||
		!dataFiles.includes(picture.data)
	) {
		say('"picture" needs "data": a CSV file in the data folder, for the home-page chart.');
	}
	if (!isText(picture.alt)) say('"picture" needs "alt": the chart described in words.');
}

function checkPhotoPicture(value: unknown, imageFiles: string[], say: (problem: string) => void) {
	const picture = (value ?? {}) as Record<string, unknown>;
	if (!isText(picture.image) || !imageFiles.includes(picture.image)) {
		say('"picture" needs "image": a file in the images folder.');
	}
	for (const field of PHOTO_ATTRIBUTES) {
		if (!isText(picture[field])) say(`"picture" needs "${field}".`);
	}
}

function isText(value: unknown): value is string {
	return typeof value === 'string' && value.trim() !== '';
}

/** Each use of the named components in some Markdown, with its text attributes. */
function tagsIn(
	markdown: string,
	names: string[]
): { name: string; attributes: Record<string, string> }[] {
	const tag = new RegExp(`<(${names.join('|')})\\b([^>]*)>`, 'g');
	return [...markdown.matchAll(tag)].map((match) => ({
		name: match[1],
		attributes: Object.fromEntries(
			[...match[2].matchAll(/([\w-]+)="([^"]*)"/g)].map((attribute) => [attribute[1], attribute[2]])
		)
	}));
}
