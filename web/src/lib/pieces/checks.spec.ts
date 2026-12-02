import { describe, expect, it } from 'vitest';
import { checkPiece, type PieceFiles } from './checks.ts';
import { isVerdict, verdictLabel } from './verdicts.ts';

const SOURCE = {
	id: 'statcan-10-10-0005',
	name: 'Statistics Canada',
	url: 'https://www150.statcan.gc.ca/'
};

/** A complete story, with any parts replaced. */
function story(
	changes: Partial<PieceFiles> = {},
	header: Record<string, unknown> = {}
): PieceFiles {
	return {
		type: 'stories',
		slug: 'a-story',
		header: {
			title: 'A story',
			summary: 'What it found.',
			data_note: 'Frozen figures.',
			date: '2026-12-02',
			picture: { data: 'figures.csv', alt: 'A chart.' },
			sources: [SOURCE],
			...header
		},
		body: '<Scrolly chart={StackedArea} data={figures} title="T" source="statcan-10-10-0005">',
		dataFiles: ['figures.csv'],
		imageFiles: [],
		...changes
	};
}

/** A complete claim, with any header fields replaced. */
function claim(header: Record<string, unknown> = {}): PieceFiles {
	return {
		type: 'claims',
		slug: 'a-claim',
		header: {
			claim: 'Something happened.',
			verdict: 'not-quite',
			short: 'Not as described.',
			seen: 'Social media, November 2026',
			date: '2026-12-02',
			sources: [SOURCE],
			...header
		},
		body: 'The full answer.',
		dataFiles: [],
		imageFiles: []
	};
}

describe('piece checks', () => {
	it('passes a complete story and claim', () => {
		expect(checkPiece(story())).toEqual([]);
		expect(checkPiece(claim())).toEqual([]);
	});

	it('names the piece and each missing field', () => {
		expect(checkPiece(story({}, { title: '', date: '2 December' }))).toEqual([
			'stories/a-story: the header needs "title".',
			'stories/a-story: the header needs "date", written as YYYY-MM-DD.'
		]);
	});

	it('stops a chart with no source, or a source not listed', () => {
		const unnamed = '<Scrolly chart={StackedArea} data={x} title="T">';
		expect(checkPiece(story({ body: unnamed }))).toEqual([
			'stories/a-story: a <Scrolly> chart does not name its source.'
		]);
		const unlisted = '<StackedArea data={x} source="elsewhere" />';
		expect(checkPiece(story({ body: unlisted }))).toEqual([
			'stories/a-story: a <StackedArea> chart names "elsewhere", which is not in "sources".'
		]);
	});

	it('stops a photo without a credit or licence', () => {
		const body = '<Photo src={harbour} alt="A harbour" credit="" />';
		expect(checkPiece(story({ body }))).toEqual([
			'stories/a-story: a <Photo> has no credit.',
			'stories/a-story: a <Photo> has no licence.'
		]);
	});

	it('needs a home-page picture whose data file exists', () => {
		expect(checkPiece(story({ dataFiles: [] }))).toEqual([
			'stories/a-story: "picture" needs "data": a CSV file in the data folder, for the home-page chart.'
		]);
	});

	it("checks a claim's verdict and keeps its short answer short", () => {
		expect(checkPiece(claim({ verdict: 'maybe' }))).toEqual([
			'claims/a-claim: "verdict" must be one of the listed verdicts, or { custom: "your wording" }.'
		]);
		expect(checkPiece(claim({ verdict: { custom: 'Too early to tell' } }))).toEqual([]);
		expect(checkPiece(claim({ short: 'x'.repeat(201) }))).toEqual([
			'claims/a-claim: "short" is 201 characters; keep it to 200.'
		]);
	});

	it('needs each source to be complete', () => {
		expect(checkPiece(claim({ sources: [{ id: 'x', name: 'X', url: 'http://x' }] }))).toEqual([
			'claims/a-claim: source 1 needs an id, a name and an https:// url.',
			'claims/a-claim: the header must list at least one source.'
		]);
	});
});

describe('verdicts', () => {
	it('accepts listed verdicts and custom wording only', () => {
		expect(isVerdict('no')).toBe(true);
		expect(isVerdict('maybe')).toBe(false);
		expect(isVerdict({ custom: '  ' })).toBe(false);
		expect(verdictLabel('missing-context')).toBe('Missing context');
		expect(verdictLabel({ custom: ' Too early to tell ' })).toBe('Too early to tell');
	});
});
