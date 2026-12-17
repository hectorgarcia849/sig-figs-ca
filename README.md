# public_spend_tracker

A public, non-partisan explorer of Canadian government spending: federal, every
province and every territory, grouped by function of government (COFOG). Every
figure links to its source.

See [docs/PLAN.md](docs/PLAN.md) for the full plan.

**Status:** step 1 (local pipeline) and step 2 (the public site, in English
and French) are complete. The site is published on Firebase Hosting at
https://sigfigs.ca, with www.sigfigs.ca redirecting to it (see
[infra/README.md](infra/README.md)). Step 3's Compare page is built (from data files made with
the site; the API is deferred until it is needed). Step 4, automation, is
under way: GitHub Actions checks for new data every weekday and releases after
approval (see [.github/workflows/README.md](.github/workflows/README.md)).

## Setup

Requires [uv](https://docs.astral.sh/uv/) and, for the site, Node 24 with
pnpm (turn it on once with `corepack enable pnpm`). [just](https://just.systems)
is optional (`brew install just`); each command is also shown in plain form.

```bash
just setup          # or: uv sync --all-packages && pnpm --dir web install
```

## Use

Everything goes through one command, `pst`:

```bash
just update         # or: uv run pst update     download new releases, then build if anything new arrived
just status         # or: uv run pst status     what is downloaded and built
just extract        # or: uv run pst extract    download only
just build          # or: uv run pst build      build only
just diff           # or: uv run pst diff       what changed since the approved build
just lineage        # or: uv run pst lineage    trace the newest build from downloads to the site
just approve        # or: uv run pst approve    approve the newest build for the public site
just export         # or: uv run pst export     write the approved build's data to web/data/
just sync-pull      # or: uv run pst sync pull  bring the bucket's new files into data/
just sync-push      # or: uv run pst sync push  send data/'s new files to the bucket
```

Downloads land in `data/raw/source=statcan/table=<number>/release=<date>/`;
only tables with a new release are downloaded. `update` stops before building
if any download fails, and only builds when a download is newer than the
newest build (`build` always builds).

Each build checks every dataset and saves only if every check passes. The
result is `data/serving/build=<id>/fiscal.duckdb`, with `build_manifest.json`
recording how it was made. The database holds the model tables plus the
measure views defined in [schema/serving.sql](schema/serving.sql).

Before approving, `diff` shows what changed between the newest build and the
approved one. It compares every model dataset row by row, using the layout
each transformer declares (which columns identify a row, which are numbers to
compare, which text to track), so a new source is reviewed as soon as its
transformer has a layout. The report covers rows that vanished (which should
never happen), new source releases, a summary of changes by dataset, years
added, headline totals, revised spending by government with the 25 largest,
the largest revisions in every other dataset, revised population, prices and
GDP, and checks. It prints the report and saves it in the new build's folder
as `changes-vs-<approved build>.md`, with every change, one line per changed
value, in `changes-vs-<approved build>/<dataset>.csv` (one file per dataset
that changed). Compare any two builds with
`pst diff <build> --against <other build>`.

To review how a build was made, `lineage` writes one page, `lineage.html` in
the build's folder (open it in a browser; it needs no internet). It draws the
build as a graph: downloads, staged datasets, model datasets in the order they
are built, the serving database and the site's files. Click a box to light up
everything it comes from and everything made from it, and to see its details:
the download addresses and fingerprints, rows, every check and its result, the
layout, and the code that made it. The code is taken from the git commit the
build recorded, and `schema/serving.sql` is compared with the fingerprint the
build saved. The page also notes datasets in the code that the build does not
have yet, and datasets that declare no inputs (their rows come from the code,
or from downloads they read themselves). Trace another build with
`pst lineage <build>`, or save the page elsewhere with `--out <file>`.

A build is only a candidate until it is approved: `approve` records the
newest complete build (or the one given, e.g. `pst approve <id>` to roll back)
in `data/serving/current.json`. `export` copies the approved build's figures
into JSON files in `web/data/` (not kept in git), which the site is built from.
Export another build with `--build <id>` (e.g. to look at it before approving
it) or to another folder with `--out <folder>`.

The permanent copy of `data/` is the Cloud Storage bucket
`gs://ca-pol-econ-data` (same folders; see `infra/storage.tf`). `pst sync`
copies between them with `gcloud storage rsync`: it never deletes anything,
never overwrites a file already at the other end, and copies manifests last,
so a half-finished sync is ignored like a half-finished download. The approval
(`serving/current.json`) always comes down with a pull, and only goes up with
`pst sync push --with-approval`. Add `--dry-run` to see what would be copied.

To use a data folder other than `./data`, pass `--data-root` (e.g.
`uv run pst --data-root /tmp/test build`) or set `PST_DATA_ROOT`.

Every run of `extract`, `build`, `approve` or `export` writes a log to `data/logs/`. Problems that
need attention start with `SOURCE CHANGED` (Statistics Canada changed a table)
or `CHECK FAILED`:

```bash
grep -rE "SOURCE CHANGED|CHECK FAILED" data/logs/
```

## Research data

Data for the owner's own research, never part of the site, has its own two
commands and its own folder, `data/research/` (laid out like `data/`):

```bash
uv run pst research-extract     # download what is new in every research source
uv run pst research-extract --only federal_register   # or only some sources
uv run pst research-build       # build data/research/serving/build=<id>/research.duckdb
uv run pst lineage --research   # trace the newest research build, like a site build
```

It holds Statistics Canada's Canadian International Merchandise Trade (CIMT)
files from 2012: imports (10-digit HS codes) and domestic exports (8-digit
codes), every month, by country, province and US state. Each year's zip is a
published file of its own; the extractor first compares the server's size and
date with the stored release, so unchanged years are not downloaded again.

It also holds the official trade documents behind US tariffs on Canadian goods
and Canada's counter-tariffs, from 2018:

| Source | What is downloaded |
|---|---|
| `federal_register` | every document of the US trade agencies (USTR, CBP, ITA, ITC, BIS, Foreign-Trade Zones Board) and every presidential document: each month's list and each document's XML |
| `canada_gazette` | every issue of Parts I and II: yearly indexes, tables of contents, and every page they link to |
| `usitc_hts` | Chapter 99 of every US tariff schedule release (PDF), stored under the date it took effect |
| `cbp_csms` | CBP's three lists of Canadian energy products at the 10% IEEPA rate |
| `usitc_tariff_database` | not downloaded: the owner downloads USITC's yearly tariff database by hand (see below) |

The Federal Register and the Gazette are saved in batches (like news), so an
interrupted download can simply be run again. The first download takes a few
hours. Reading the tariff schedule PDFs needs macOS (PDFKit); their text is
kept in `data/research/cache/`, so each PDF is read only once.

The research build is checked like the site's and writes a build manifest,
but it never touches the site's builds, approval, export or API, and
`pst sync` leaves `data/research/` out (it is gigabytes, and the daily GitHub
run does not need it). Its model tables:

| Table | One row per |
|---|---|
| `imports_monthly`, `domestic_exports_monthly` | month × code × country × province × US state (value, quantity, unit) |
| `import_codes_monthly`, `domestic_export_codes_monthly` | month × code that existed, with its names that month |
| `code_continuity` | flow × code length × product group × year × comparison: share of the year's value in codes also traded the year before, or in 2012 |
| `hts_list_codes` | tariff schedule release × Chapter 99 list (e.g. a Section 232 or 338 list) × code |
| `cbp_energy_codes` | CBP energy list × code, with CBP's commodity group |
| `federal_register_documents` | Federal Register document: number, date, type, title, agencies, citation, links |
| `gazette_instruments` | Canada Gazette Part II regulation or instrument (SOR/SI): title, act, dates, page |
| `gazette_schedule_items` | tariff item in a schedule of a Customs Tariff order (e.g. a surtax order) |
| `tariff_measures` | US tariff on Canadian goods, or Canadian surtax on US goods: act, authority, dates |
| `tariff_measure_documents` | document behind a measure (proclamation, notice, order, CBP bulletin), whether it is downloaded |
| `tariff_product_spells` | measure × product list × code × period: rate, the act, from and to dates, the documents that added and removed it |
| `tariff_base_rates` | year × 8-digit HTS line × version: the normal (MFN) and USMCA rates under the Chapter 99 duties |
| `tariff_database_citations` | year of the USITC tariff database: when it was downloaded, and how to cite it |

The tariff tables come from a reviewed list of measures,
`common/tariff_measures.py`: each measure's act, dates, rates and documents,
and where its products are listed (a Chapter 99 list, a Gazette schedule, a
CBP list, or codes written out). The products themselves are read from the
downloads, and the build checks that every list in the registry has products
and every document is downloaded. Two things are left out: effective rates
(what was actually paid, after exemptions and quotas), and the USMCA
exemption, which applies shipment by shipment, not by code.

### USITC tariff database (downloaded by hand)

`tariff_base_rates` comes from USITC's annual tariff database, one file a
year from 2012. usitc.gov refuses downloads by programs, so:

1. Download each year's zip from <https://dataweb.usitc.gov/tariff/annual>.
2. Unzip it into `data/research/manual/usitc_tariff_database/`, one folder
   per year, keeping its name (`tariff_data_2026/`). Only the `.txt` file is
   used.
3. Store it, giving the day you downloaded it:

```bash
uv run pst research-extract --only usitc_tariff_database --accessed 2026-11-28
```

Without `--accessed` the day the command runs is used. Each year is stored
as a release dated the day it was downloaded, with USITC's date on the file
and the citation in its manifest. A file that has not changed is left alone,
and a revised one becomes a new release (the old one is kept; the build uses
the newest).

Every `research-extract` run ends with a REMINDER when it is time to
download again: when the newest download is more than a month old, and from
June on, for any of the previous three years not downloaded since June 1
(USITC may revise them then).

USITC's numbers are not always exact: in 2016–2020 and 2022–2023 most
percentage rates are cut to two decimals (3.4% stored as 0.03). Use
`mfn_ad_valorem_pct`, read from the rate's legal wording (`mfn_text_rate`),
rather than `mfn_ad_val_rate`. It is empty for rates in cents per kilo and
other non-percentage rates. Cite the data as USITC asks, with the download
date from `tariff_database_citations`:

> Source: U.S. International Trade Commission's Tariff Database, accessed via
> DataWeb (https://dataweb.usitc.gov/) on November 28, 2026. For official
> tariff information, however, please refer to the U.S. Harmonized Tariff
> Schedule (HTS) available at https://hts.usitc.gov/.

Import and export 8-digit codes are different classifications, and Statistics
Canada names import codes only at 6 and 10 digits. Open the database
read-only from an analysis, e.g. `duckdb.connect(path, read_only=True)`.

## The site

```bash
just site           # or: uv run pst export && pnpm --dir web build
just web-preview    # or: pnpm --dir web preview      then open http://localhost:4173
just web-dev        # or: pnpm --dir web dev          live reload while editing
```

See [web/README.md](web/README.md) for how the site is put together, and
[infra/README.md](infra/README.md) for publishing it:

```bash
just deploy-preview # build from the approved build, check every page, put it on a preview address
just deploy-live    # make the reviewed preview the live site
```

## Tests and checks

```bash
just test           # or: uv run pytest
just lint           # or: uv run ruff check . && uv run ruff format --check .
just web-check      # or: pnpm --dir web check && pnpm --dir web lint && pnpm --dir web test
just web-e2e        # or: pnpm --dir web build && pnpm --dir web test:e2e
```

`web-e2e` opens every page of the built site in a real browser (Chromium,
installed by `just setup`) and checks it loads without errors, has no serious
accessibility problems (axe), links to the same page in the other language,
and fits a phone screen.

Tests run offline against a fake Statistics Canada server.

## Layout

```
docs/PLAN.md                 the plan
schema/serving.sql           the measure views: the contract with the API and site
pipeline/                    the data pipeline (Python package)
  src/public_spend_tracker_pipeline/
    cli.py                   the pst command: extract, build, update, status, approve, export
    registry.py              every source we download, its downloader, and what each build makes of it
    common/settings.py       tables and governments we use, folders, connection settings
    common/paths.py          where every data file lives
    common/logs.py           logging to the screen and a log file per run
    common/sync.py           pst sync: copies between data/ and the Cloud Storage bucket
    common/http_client.py    web connections that retry brief server problems
    extract/statcan.py       downloads Statistics Canada tables as published
    transform/base.py        what every transformer declares, and shared checks
    transform/staged_statcan.py  cleans each Statistics Canada table into a staged dataset
    transform/statcan_sql.py     SQL pieces shared by the model transformers
    transform/model_reference.py jurisdictions and the COFOG function tree
    transform/model_spending.py  spending in the four views, and municipal transfers
    transform/model_context.py   CPI, population and GDP by fiscal and calendar year
    transform/model_sources.py   the source behind every figure, with links
    build/run.py             runs every step in order, checks, saves the database
    build/serving.py         adds the measure views and build_info, and checks them
    build/needed.py          whether the downloads are newer than the newest build
    release/diff.py          what changed between two builds: the report, and every revision as CSV
    release/approve.py       records which build the public site shows
    release/export.py        writes a build's figures as JSON for the site
  tests/
web/                         the public site (SvelteKit); see web/README.md
infra/                       Terraform for Firebase Hosting, and deploy.sh; see infra/README.md
justfile                     every project command
```

## Licences

- **Code:** MIT (see [LICENSE](LICENSE)).
- **Figures published by the site** (including CSV downloads):
  [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/),
  crediting this site and Statistics Canada.
- **Statistics Canada data** is used under the
  [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada).
