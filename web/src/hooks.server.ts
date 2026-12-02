/**
 * Runs while pages are built (and in the local dev server), never in the browser.
 *
 * Gives charts a stand-in for the browser's page (linkedom), so Observable
 * Plot can draw every chart straight into the built HTML.
 */
import type { ServerInit } from '@sveltejs/kit/hooks';
import { parseHTML } from 'linkedom';

export const init: ServerInit = () => {
	const { document } = parseHTML('<!doctype html><html><body></body></html>');
	globalThis.chartDocument = document as unknown as Document;
};
