// Data every page needs: the site's full address (for links search engines
// read), when the data was built, the years covered, the sources (for source
// lines), and the lists of governments and functions (for navigation and names).
//
// Pages are built with the address set in vite.config.ts, so siteUrl is the
// published address (e.g. https://public-spend-tracker.web.app), not the build
// machine's.
import { readFunctions, readJurisdictions, readMeta } from '#lib/server/data.ts';
import { piecesOf } from '#lib/server/pieces.ts';
import { fiscalYears } from '#lib/server/series.ts';
import type { LayoutServerLoad } from './$types';

export const load: LayoutServerLoad = ({ url }) => {
	const meta = readMeta();
	return {
		siteUrl: url.origin,
		build: {
			builtAt: meta.built_at,
			baseYear: meta.base_year,
			firstFiscalYear: meta.first_fiscal_year,
			latestFiscalYear: meta.latest_fiscal_year
		},
		// Every series on every page lists one figure per year, in this order.
		years: fiscalYears(meta.first_fiscal_year, meta.latest_fiscal_year),
		sources: meta.sources,
		jurisdictions: readJurisdictions(),
		functions: readFunctions(),
		// The navigation lists Ideas once the first idea is written.
		hasIdeas: piecesOf('ideas').length > 0
	};
};
