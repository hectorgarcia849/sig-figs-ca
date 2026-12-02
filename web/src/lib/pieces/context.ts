/**
 * What the parts of a piece (charts, photos) need from the page around them:
 * the sources listed in the piece's header, so a chart can credit its source
 * by id. The page showing a piece sets them; the parts read them.
 */
import { getContext, setContext } from 'svelte';
import type { PieceSource } from './checks.ts';

const SOURCES = Symbol('piece sources');

/**
 * Called by the page showing a piece, before the piece is drawn. It passes a
 * function, so moving from one piece to another updates the sources.
 */
export function setPieceSources(sources: () => PieceSource[]): void {
	setContext(SOURCES, sources);
}

/**
 * The piece's sources, for a part of it to look one up by id (the build
 * checks that it exists). Call while the part is set up; read the result later.
 */
export function usePieceSources(): () => PieceSource[] {
	return getContext<(() => PieceSource[]) | undefined>(SOURCES) ?? (() => []);
}
