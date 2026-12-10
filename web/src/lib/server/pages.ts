/**
 * Every page address of the site, for the sitemap and the page checks.
 */
import { governmentCodes } from '#lib/model/governments.ts';
import { functionIds, readJurisdictions } from './data.ts';
import { allPieces, piecesOf } from './pieces.ts';

/** Every page, e.g. /, /governments, /governments/on. */
export function allPageAddresses(): string[] {
	return [
		'/',
		'/governments',
		...governmentCodes(readJurisdictions()).map((code) => `/governments/${code}`),
		'/functions',
		...functionIds().map((id) => `/functions/${id}`),
		'/compare',
		'/ridings',
		'/announcements',
		'/about',
		'/stories',
		'/claims',
		'/trackers',
		'/where-the-money-goes',
		'/privacy',
		// The ideas listing joins the site with the first idea.
		...(piecesOf('ideas').length > 0 ? ['/ideas'] : []),
		...allPieces().map((piece) => piece.address)
	];
}
