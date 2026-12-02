/**
 * The verdicts a claim can have, in words only (no colour scale: a colour
 * would read as a score, and words work for every reader).
 *
 * A claim names one of these by its key (`verdict: not-quite`), or gives its
 * own wording when none fits (`verdict: { custom: "Too early to tell" }`).
 * Revising the list is a change here only.
 */
export const VERDICTS = {
	true: 'True',
	'mostly-true': 'Mostly true',
	'missing-context': 'Missing context',
	'not-quite': 'Not quite',
	no: 'No'
} as const;

export type VerdictKey = keyof typeof VERDICTS;

/** A claim's verdict as written in its Markdown header. */
export type Verdict = VerdictKey | { custom: string };

/** Whether a value from a claim's header is a verdict this site accepts. */
export function isVerdict(value: unknown): value is Verdict {
	if (typeof value === 'string') return value in VERDICTS;
	if (typeof value === 'object' && value !== null && 'custom' in value) {
		const custom = (value as { custom: unknown }).custom;
		return typeof custom === 'string' && custom.trim() !== '';
	}
	return false;
}

/** The words shown for a verdict, e.g. "Not quite". */
export function verdictLabel(verdict: Verdict): string {
	return typeof verdict === 'string' ? VERDICTS[verdict] : verdict.custom.trim();
}
