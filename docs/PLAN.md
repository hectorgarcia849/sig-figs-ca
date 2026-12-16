# public_spend_tracker: plan

Status: planning complete for M1, nothing built yet. This project replaces
`govt_policy` (the US/Canada trade-action tracker) entirely and will live in a
new repository, `public_spend_tracker`.

## Goal

A public, non-partisan explorer of Canadian government spending, federal and
every province and territory. It shows what the money goes to, who proposed
and approved it, who benefits, and how it compares across provinces, with
other countries and with the wider economy. Every figure links to its source.

| Tier | Audience | What they get |
|---|---|---|
| Free | Public | Level 1 (where the money goes) and level 2 (who benefits), party origin, context |
| Paid (later) | Businesses, researchers | Level 3 (estimated economic effects) and level 4 (program evaluation), exports, API, alerts |

Everything is free for now. The free tier builds the credibility the paid tier
depends on.

## Decisions

| Area | Decision |
|---|---|
| Jurisdictions | Federal, all 10 provinces, all 3 territories |
| What counts as spending | Everything in the budget, including tax expenditures |
| Excluded | Crown corporations, Canada and Quebec Pension Plans |
| Municipalities | Not tracked on their own; included in the province-wide view, shown as a transfer bucket in the provincial-government view |
| Main grouping | COFOG (UN/OECD Classification of the Functions of Government): 10 functions |
| Second tag | COFOG sub-functions, only where they pass accuracy checks |
| Secondary tags | Economic type, who benefits, region, our own themes |
| History | As far back as clean data allows; no PDF digging |
| Revisions | Every figure is stored with the Statistics Canada release it came from |
| Languages | The site is English only (changed 2026-12-02, see Site redesign; it was bilingual) |
| Accessibility | WCAG 2.1 AA |

## Spending views

The Statistics Canada data supports four views. Every page states which one it shows.

| View | Source | Detail | Use |
|---|---|---|---|
| **Federal** | 10-10-0024-01 | 10 functions + sub-functions | Federal pages |
| **Province-wide** | 10-10-0005-01 | 10 functions + sub-functions | Default for each province and for every comparison between provinces (function pages, map, Compare) |
| **Provincial government only** | 10-10-0024-01, plus 10-10-0020-01 for the municipal bucket | 10 functions only | What the provincial government itself spends; where party and budget-measure data will attach later |
| **Canada combined** | 10-10-0005-01 | 10 functions + sub-functions | National totals |

Why two province views: each province splits services differently between the
province and its municipalities. Ontario, for example, spent $6.7B on policing
provincially and $8.7B through municipalities in 2024-25. Comparing provincial
governments alone would mislead, and Statistics Canada advises against it.
Province-wide figures combine the province with its municipalities, hospitals,
school boards, universities and colleges, and remove transfers among them, so
provinces can be compared fairly.

Canada combined removes transfers between governments (about $140B in 2024-25),
so each dollar is counted once. For example, housing support: federal $5.1B
plus province-wide $10.8B, but Canada combined is $10.8B, because the federal
amount was transferred to provinces and cities that spent it.

Federal figures can be shown **including or excluding transfers to other
governments** (one switch on federal pages). Excluding them is worked out per
function as federal − (Canada combined − all provinces combined): $519.7B
including and $379.4B excluding in 2024-25. It works for the 10 functions but
gives negative figures below that, so federal sub-functions are shown including
transfers only. The provincial-government view has no "excluding" figure yet.

## Data findings (checked 2026-11-12)

- **Years:** fiscal 2008-09 to 2024-25. Statistics Canada's year "2024" means
  fiscal 2024-25 (April to March). The 2025-26 release is expected around late
  November 2026.
- **Revisions:** the latest year is marked preliminary and the year before revised.
- **Accuracy:** sub-functions add up to their function totals within $2–3M
  (rounding). Statistics Canada publishes about 50 sub-functions; some minor
  groups are merged into "not elsewhere classified".
- **Gaps:** the provincial-government-only view has no sub-functions. Municipal
  sub-functions exist only from 2016.
- **Operating spending only:** the function figures exclude capital purchases
  (roads, buildings, equipment) and depreciation. This matters most for
  transport and housing, and the methodology page must say so prominently.
- **Interest:** interest on all government debt is under General public services.
- **Exclusions already applied by Statistics Canada:** Crown corporations
  (government business enterprises) and the pension plans are excluded from
  every view we use. No adjustment needed.
- **Tax expenditures:** not in this data. They arrive in M2 from the federal
  Report on Federal Tax Expenditures, then from provincial reports.
- **Municipal bucket:** municipalities' "grants from general government units".
  It includes some federal money and is not broken down by function.
- **Reconciliation:** federal function total ($519.7B in 2024-25) equals federal
  expense ($534.5B) minus depreciation ($14.8B). Provincial totals reconcile the
  same way.

## Context data

| Series | Source | Frequency | Fiscal-year conversion |
|---|---|---|---|
| Consumer price index | 18-10-0004-01 (territories use capital cities) | Monthly | Exact: April–March average |
| Population | 17-10-0009-01 | Quarterly | Exact: July 1 estimate |
| National GDP | 36-10-0104-01 | Quarterly | Exact: sum of four quarters |
| Provincial GDP | 36-10-0222-01 | Annual | Blended: 75% of year N + 25% of year N+1 |

Each context value is stored twice: the fiscal-year value (with a column
recording the method: exact or blended) and the plain calendar-year value.

Measures shown on the site: nominal dollars, real dollars (latest fiscal year's
dollars by default, adjusted with each jurisdiction's own CPI), per person, real
per person, and share of GDP. They are defined once in `schema/serving.sql`.

## Milestones

| | Milestone | Level |
|---|---|---|
| M1 | **Backbone:** the four views above, by COFOG function and sub-function, with context data. **Ship a public view right after M1.** | 1 |
| M2 | **Federal detail:** spending by department and program, estimates vs. actuals, tax expenditures | 1 |
| M3 | **Federal measures:** budget measures linked from announced → authorized → spent; PBO costings; party origin and votes | 1 |
| M4 | **Provincial detail:** M2–M3 for each province, ordered by data quality and population | 1 |
| M5 | **Who benefits:** recipients, regions and ridings, industries, budget impacts reports, income distribution | 2 |
| M6 | **Explorer:** government → party → function → measure → recipient → source | 1–2 |
| M7 | **Global context:** OECD and IMF comparisons, economic backdrop | context |
| M8+ | **Paid tier:** economic multipliers, simulations with ranges, program evaluations, API and exports | 3–4 |

The site redesign (see "Site redesign" below) comes before M2.

## M1 technical design

### Pipeline (Python)

```
Statistics Canada data API (free, no key)
  → raw      files exactly as downloaded, with manifest; never edited, kept forever
  → staged   cleaned and typed, one dataset per source table
  → model    jurisdictions, COFOG functions, spending, context, sources
  → serving  one DuckDB file the API serves
```

- **Extractors** fetch source files into `raw/` and write a manifest
  (URL, fetch time, checksum, release date).
- **Transformers** (plain Python classes) each produce one dataset. Each declares
  its name, inputs, a `transform()` (DuckDB SQL or Python) and `checks()`
  (for example: sub-functions add up to their function, no duplicate keys,
  labels present in both languages).
- **A small runner** runs transformers in dependency order, writes Parquet,
  records lineage, and stops the build if a check fails.

### Storage (Cloud Storage, one bucket)

```
gs://ca-pol-econ-data/     (the project ID, then "-data")
├── raw/source=statcan/table=<product_id>/release=<date>/   (files + _manifest.json)
├── staged/dataset=<name>/release=<date>/data.parquet
├── model/dataset=<name>/build=<build_id>/data.parquet
└── serving/
    ├── build=<build_id>/fiscal.duckdb + build_manifest.json
    └── current.json      record of the approved build
```

Every folder below the top level is named "label=value", so tools such as
DuckDB can read the release date or build ID straight from the path. A build ID
is the UTC time the build started, e.g. `20261114-153000`.

Everything is kept: raw files hold the revision history, and the whole folder
is a few tens of megabytes (builds are about 2 MB). Revisit automatic deletion
when large datasets arrive (M5). Versioning keeps a replaced file's old
version for a year; only the approval (`current.json`) is ever replaced, so
this keeps a history of approvals.

The bucket has the same folders as the local `data/` folder. `pst sync pull`
and `pst sync push` copy between them (with `gcloud storage rsync`): nothing
is deleted, nothing at the other end is overwritten, and manifests are copied
last, so a half-finished sync is ignored. The approval comes down with every
pull and only goes up when asked (`--with-approval`). `pst update` only builds
when a download is newer than the newest build, so a daily schedule does not
make a build a day.

### Serving

- The approved DuckDB file is **built into the API's container image** at
  release. Each data release is a new Cloud Run version, so code and data are
  always tested and deployed together, and rollback is Cloud Run's built-in
  version rollback.
- Revisit when recipient-level data (M5) makes the file large: mount the bucket
  read-only, or move large tables to BigQuery or Postgres.
- Measures (real, per person, share of GDP) are defined once as SQL views
  inside the DuckDB build.

### API (FastAPI on Cloud Run, read-only) — deferred

Decided 2026-11-16: not built yet. Compare is served by data files built
with the site (see Front end), which cover it fully with no server. The API
is built when there is a need the files cannot meet: data too large to ship
as files (M2 program detail, M5 recipients), outside users who want queries,
or the paid tier. It then slots in behind the same Compare page. The design
below stands for when it is built.

```
GET /api/v1/meta            build id, releases, years, measures, notes
GET /api/v1/governments     codes, type, English and French labels
GET /api/v1/functions       COFOG tree with sub-function availability
GET /api/v1/spending        ?gov= &function= &level=1|2 &from= &to=
                            &measure=nominal|real|per_capita|real_per_capita|pct_gdp
                            &counting=federal|province_wide|provincial_government|canada
                            &context=fiscal|calendar &transfers=included|excluded
                            &format=json|csv
GET /api/v1/context         ?gov= &series=population,cpi,gdp
GET /api/v1/sources/{id}    source table, release, link, checksum
```

Data responses use codes only; labels come from the reference endpoints.
Every response carries units, build id and source ids. Long cache lifetimes,
keyed to the build id. TypeScript types are generated from the API's OpenAPI
spec so the front end cannot drift from it.

### Front end (SvelteKit + TypeScript)

- Pages are pre-built at release with their own data included. `pst export`
  writes the approved build's figures to `web/data/` as JSON, and each page
  takes only its own rows at build time. After loading, controls update charts
  instantly in the browser.
- **Compare** (governments side by side; up to 7, the number of colours that
  stay distinct for colour-blind readers) reads data files built with the
  site: `/data/compare/total.json` and one per function with its
  sub-functions (about 40 KB compressed each). Its choices live in the
  address, so a comparison is shared by copying the link. It starts with
  total spending per person in the four largest provinces. Comparing
  functions against each other is for later.
- Pages: Home (Canada combined), Government (×14), Function (×10 and
  sub-functions), Compare, Methodology and sources, About.
- Province pages switch between **Province-wide** (default) and
  **Provincial government only**.
- Shared controls: measure, year, view, language; calendar-year context values
  behind an advanced toggle.
- Addresses shared across languages: `/en/governments/on`, `/fr/governments/on`.
  The federal page is `/en/governments/federal`. `/` is a bilingual welcome
  page with English and Français side by side. (Replaced by the site
  redesign: English only, no language prefix, and a new home page at `/`.)
- Every chart: takeaway title, "view as table", source line, CSV download, units
  shown, colour-blind-safe palette. Charts are drawn into the HTML at build time
  (Observable Plot with linkedom) and redrawn in the browser when a switch changes.
- Totals stay in billions from $1B up ("$1,137.1B", never trillions); fiscal
  years are "2024-25" in English and "2024-2025" in French.
- Libraries: typed message files for interface text (`en.ts`, `fr.ts`; a
  missing French phrase fails the build), Observable Plot and d3-hierarchy (charts),
  simplified Statistics Canada boundaries (map), plain CSS with Svelte scoped
  styles and CSS variables.
- Number formatting follows Canadian English and French conventions
  ("$12.3B" / "12,3 G$").

### Release process

1. The pipeline runs on a schedule (GitHub Actions), builds, runs checks and
   writes a **"what changed" report** (`pst diff`): rows that vanished, new
   source releases, changes by dataset, years added, headline totals, revised
   past figures by government with the 25 largest, the largest revisions in
   every other dataset, revised context data, and check results. Every dataset
   is compared using the layout its transformer declares, so new sources are
   covered automatically. Every change goes in one CSV per dataset beside the
   report, in the new build's folder (`changes-vs-<approved>.md`,
   `changes-vs-<approved>/<dataset>.csv`).
2. The release **waits for approval** (GitHub environment protection).
3. On approval: build the API image with the approved DuckDB file, deploy to
   Cloud Run, rebuild the pages from the same data, deploy to Firebase Hosting.
4. After release: automatic checks that live numbers match the build, and a
   **release summary** for review. The same summary feeds the public revision
   history on the Methodology page.

While there is no API, step 3 is: rebuild the pages from the approved build
and deploy to Firebase Hosting. GitHub Actions runs it (`pipeline.yml` in
`.github/workflows/`, described in the README there): every weekday it checks
for new data, and when there is something to release (new data, or new code on
`main`) it builds, checks every page, puts the site on a preview address and
opens an issue with the report. Approving the waiting release job records the
build in `current.json`, promotes exactly that preview, and checks the live
`build.json` names the approved build (and the code's commit). Two Google
Cloud robot accounts do the work, signed in without stored keys: the daily one
can only add files to the data bucket, and only the release one can change
the approval. By hand, the same release is `pst approve`,
`just deploy-preview` and `just deploy-live`.

The site is at https://sigfigs.ca (bought 2026-11-19, live 2026-11-24), with
www.sigfigs.ca redirecting to it; both are managed by Terraform
(`custom_domain`, `redirect_www`). The free `web.app` address keeps working,
but every page names sigfigs.ca as its address, so search engines list it
there.

### Hosting and cost (Google Cloud, `us-central1`)

| Need | Service |
|---|---|
| Data files | Cloud Storage |
| API | Cloud Run, scale to zero, capped maximum instances |
| Front end and CDN | Firebase Hosting, with `/api` routed to Cloud Run |
| Pipeline and deploys | GitHub Actions, using workload identity federation (no stored keys) |
| Images | Artifact Registry |
| Infrastructure | Terraform |
| Guardrail | Billing budget alert |

Environments: local and prod only. Expected cost for M1: roughly $0–5 a month
plus a domain, within the free tiers (to confirm against current pricing).

## Repository layout

```
public_spend_tracker/
├── README.md
├── justfile                  one command list: setup, test, pipeline, dev, release
├── pyproject.toml            uv workspace root
├── docs/                     PLAN.md, methodology.md, decisions/
├── schema/serving.sql        contract between pipeline and API
├── pipeline/                 extract → transform → build (Python)
├── api/                      FastAPI + Dockerfile (Python)
├── web/                      SvelteKit + TypeScript
├── infra/                    Terraform
└── .github/workflows/        ci.yml, pipeline.yml, release.yml
```

Tooling: `uv`, `ruff`, `pyright`, `pytest` for Python; `pnpm`, `svelte-check`,
ESLint, Prettier, Vitest, Playwright (with axe accessibility checks) for the web.

## News and citations (step 5, agreed 2026-11-25)

News sources are used as citations and as private research material, never
reproduced. The first is Government of Canada news on Canada.ca (news releases
and backgrounders, English and French, back to November 2016); more sources
follow the same rules.

- **Terms:** Canada.ca allows non-commercial reproduction with credit;
  commercial redistribution needs each department's written permission. So the
  site shows only what a citation needs (title, date, department, type, link),
  never excerpts or text, and no Government of Canada wordmarks.
- **Sources described once:** each news source is one settings entry naming its
  publisher, how its listing is read (Canada.ca's news API first; a generic
  RSS/Atom reader later), its licence and its reuse rule (`cite_only`).
- **Download:** the listing (new items since the newest one held), then each
  item's full page, fetched one at a time at a polite pace and kept untouched in
  the private bucket. The history back to 2016 (about 70,000 pages) is filled in
  once from a laptop by a command that can resume; after that, runs fetch only
  new pages.
- **Public and private kept apart:** `news_items` (source, link, link in the
  other language, date, department, type, title, topics, minister) is in the
  public database. The cleaned full text is in a separate private database,
  `library.duckdb`, with full-text search. Nothing public (`pst export`, the
  site, any data release) reads that file, and a test checks it.
- **Release review:** news goes live once a week (Mondays), so there is one
  review a week; the review lists new announcements without their text.
- **Weekly download (agreed 2026-11-28):** Monday's scheduled run adds
  `--news` (and the Run workflow button has a "Download news too" box). It
  fetches only pages of articles from the last 30 days; older pages are left to
  `pst backfill-news` on the laptop. On GitHub it waits through one 20-minute
  cool-down at most (the job's limit is 60 minutes), and incomplete news is a
  warning, not a failure, so it never holds back Statistics Canada data. The
  review report's News section says how many recent articles have no page yet.
- **Site:** `/en/announcements` and `/fr/announcements`: titles linking to
  Canada.ca, filtered by department, type and month, with
  "Source: Government of Canada (Canada.ca)".
  Built 2026-11-28: `pst export` writes `news_items.json` (an empty list for a
  build without news); the site splits it into one file per month
  (`/data/announcements/<month>.json`), with the newest month built into the
  page. The department filter covers the chosen month. The French page lists
  the English titles for now, with a note and a link to each French version.
  Articles whose page is not downloaded yet show "Department not yet known".

## Site redesign (agreed 2026-12-02)

A restructure and new look for sigfigs.ca, done before M2. Mockups are in a
private design canvas (Washington Post layout).

**Content types.** Four kinds, and the nav is Stories · Ideas · Claims ·
Trackers · About. Each item opens its own listing page (`/stories`, `/ideas`,
`/claims`, `/trackers`, `/about`); the home page mixes them.

| Type | What it is | Data |
|---|---|---|
| Story | A data story: a quantitative investigation, often with a scrolling chart | Frozen CSVs inside the piece |
| Idea | An essay engaging with economic thought; words and mostly photographs | Usually none |
| Claim | A short response to a claim about a political event seen on social media; can run longer when needed | A figure or two, with sources |
| Tracker | Live pages fed by the pipeline (the current pages) | The build's data |

**Home page.** A masthead ("SigFigs" with a typed-in title and subtitle), the
section nav, then Stories and Ideas together as one row each (words on the
left, a large picture on the right), Claims in a right-hand column, and the
Trackers as a full-width band.

**Look.**
- Colours: "Newsprint". Dark by default (page #121212, text #F3F1EC, gold
  accent #E3B341); light mode "Paper" (page #FAF8F3, ochre accent #8F5500).
  A switch changes modes and the choice is remembered.
- Charts and photos may use colours beyond the site palette, from a
  colour-blind-checked set of series colours with a version for each mode.
  An entity keeps its colour across charts.
- Type: Source Serif 4 and Inter, self-hosted (the security policy blocks
  other domains).

**Language.** The whole site is English only. The French pages and the
language prefix in addresses go; old `/en/` and `/fr/` addresses are not
redirected, because no links to them had been shared.

**Story workshop.** Stories, Ideas and Claims are researched anywhere, with
data from any source. Nothing ties them to the pipeline.
- A finished piece is a folder copied into
  `web/src/content/<stories|ideas|claims>/<slug>/`: a Markdown file, its
  frozen data (`data/`) and photos (`images/`). Its details (title, date,
  sources, home-page picture) sit in the Markdown file's header.
- **One renderer:** the site draws every piece with its shared styles and chart
  components, so a style change reaches every piece, old and new. Pieces are
  previewed with the site's dev server.
- Pieces are written in Markdown with chart blocks (mdsvex). Charts come from a
  shared library; a chart made for one story lives in that story's `charts/`
  folder, built from the shared chart frame, colour names and helpers. A
  chart used by a second piece moves into the shared library.
- The build checks every piece and stops on a problem: a chart without a
  listed source, a photo without alt text, credit or licence, a missing
  home-page picture, or a claim's short answer over about 200 characters.
- **Claims:** the claim is paraphrased fairly (no names, handles or links to the
  original post; the original link is kept out of this public repository).
  The header holds the claim, the verdict, a short answer for the home page,
  where it was seen (for example "Social media, November 2026") and the date
  it was checked. The home page shows the short version; the claim's own page
  holds the full response.
- **Verdicts:** in words only, with no colour scale: True, Mostly true,
  Missing context, Not quite, No. They are kept in one list so it can be
  revised, and a claim may give a custom verdict when none fits.

**Build order.** Each step leaves a working site.

1. **English only** (built 2026-12-02): pages moved out of the `[lang]`
   folder to plain addresses (`/governments/on`); French text, the language
   switcher and the bilingual welcome page are gone; interface text lives in
   `web/src/lib/text/`.
2. **New look** (built 2026-12-02): Newsprint colours in `app.css`, dark by
   default, with a light/dark switch remembered in the browser
   (`web/static/theme.js`, which runs before the page is drawn and also works
   on the "page not found" page); Inter and Source Serif 4, self-hosted from
   the Fontsource packages; the "SigFigs" masthead, nav and footer. Charts
   already use the series colours: they are drawn with the light values and
   switched to CSS variables, so they follow the mode. The page checks run the
   accessibility tests in both modes.
3. **Home page and listing pages** (built 2026-12-02): the layout above with
   the typed title. The nav is Stories, Claims, Trackers, About, each opening
   its listing page; "Ideas" and the ideas pages are added with the first
   idea. Trackers lists the live pages: Where the money goes (the former home
   page, now at `/where-the-money-goes`), Governments, Functions, Compare,
   Ridings and Announcements, which keep their addresses. Methodology and
   sources moved into `/about`; `/methodology` is gone, with no redirect.
   Each tracker tile shows a preview, chosen per tracker in
   `web/src/lib/trackers.ts`: a small chart drawn at build time (the page's
   first chart; the table as bars where the page has no chart; the riding map,
   simplified), an image, or none. Announcements has none yet: an image is
   planned.
4. **Workshop plumbing** (built 2026-12-02): pieces live in
   `web/src/content/<stories|ideas|claims>/<slug>/` and are turned into pages
   by mdsvex. The build stops, listing every problem, if a piece is missing a
   header field, a chart names no source or one not in its header, a photo has
   no alt text, credit or licence, or a claim has an unknown verdict or a short
   answer over 200 characters (`web/src/lib/pieces/checks.ts`). Shared parts in
   `web/src/lib/pieces/`: `<Scrolly>` and `<Step>` (the chart stays in view and
   changes with the step being read; every step still reads without
   JavaScript), `<StackedArea>`, `<Photo>` and the verdict list. Pages at
   `/stories/<slug>`, `/ideas/<slug>` and `/claims/<slug>`.
5. **First pieces** (built 2026-12-02): the "Seventeen years of public
   spending, per person" story, with its figures frozen in its `data/` folder,
   and three claims from the mockup, which use real figures. The claims are
   examples written to test the site, not posts actually seen: their "seen"
   line says so, and they are replaced or removed before the site goes public.
   The ideas pages (built 2026-12-02) are ready before the first idea: an
   idea's row on the home page and `/ideas` shows its header photograph,
   cropped to 3:2 with its credit, and its page opens with that photograph.
   Ideas share the home page's main column with stories, newest first, five
   in all. "Ideas" joins the nav, and its pages the sitemap, once
   `web/src/content/ideas/` holds an idea.
6. **Trackers restyled** (built 2026-12-02): every tracker page opens with a
   trail ("Trackers › Governments") and how fresh its figures are (the
   Statistics Canada build date, where its figures come from that data).
   Charts with a single line draw it in the accent colour. The controls sit
   between rules instead of in a box, and the key figures sit under a rule
   with serif values. Party colours are CSS variables with a set for each
   mode, all at least 3:1 against the page; the conventional party hues
   cannot all be told apart with colour-blindness, so the map keeps its
   legend, labels and table.

## Deferred topics

- Visitor analytics (none at launch; wanted later. Quebec's privacy law
  requires consent for tracking; cookieless analytics avoids a banner, and the
  privacy page must be updated first)
- Sign-in with Google or Facebook accounts (wanted later; brings personal
  information, so Quebec's privacy law duties, a privacy contact and an
  updated privacy page; the site would no longer be purely static)
- Monitoring: uptime checks, error reporting
- Security basics: dependency updates, least-privilege service accounts
- Governing-party band on trend charts
- Ridings page, next round: show how a riding's result changed from one
  election to the next (winner and party, vote shares, margin, turnout).
  The 2025 election was the first on the 343 ridings of the 2023 boundaries,
  so earlier results must be matched to today's ridings; Elections Canada's
  own redistributed ("transposed") results are the source to check first
- Research assistant: an AI agent for the owner's own use that searches the
  private news library, suggests insights and site updates with citations, and
  changes nothing without the owner's review

## Principles

- Every figure links to its source table and release.
- The method is published and applied the same way to every government and party.
- Limitations are stated where the figures appear, not only on the methodology page.
- Not legal or investment advice.

## Licensing

Statistics Canada data is used under the Open Government Licence – Canada,
which allows commercial use with attribution. The code is under the MIT
licence. The figures the site publishes (pages and CSV downloads) are under
Creative Commons Attribution 4.0, crediting the site and Statistics Canada.
The fonts (Inter, Source Serif 4) are under the SIL Open Font License 1.1,
which allows serving them from the site.
