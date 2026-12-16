"""Fixed settings for the pipeline.

One place for every value the pipeline depends on: which Statistics Canada
tables, other published files (Elections Canada, Natural Resources Canada) and
news sources we use and why, where data files are stored, and how we talk to
their servers. No other module should contain a bare web address, table number or
time limit.
"""

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

# --- Where data lives -------------------------------------------------------

# Folder holding all downloaded and generated data. It is relative to the folder
# you run commands from (normally the repository root), so by default data goes
# in ./data. Set the PST_DATA_ROOT environment variable to use another folder.
DATA_ROOT = Path(os.environ.get("PST_DATA_ROOT", "data"))

# The repository's root folder, found from this file's place in it
# (pipeline/src/public_spend_tracker_pipeline/common/settings.py).
REPOSITORY_ROOT = Path(__file__).resolve().parents[4]

# The SQL file defining the measure views in every build's database: the
# contract between the pipeline and the API and site.
SERVING_SQL_FILE = REPOSITORY_ROOT / "schema" / "serving.sql"

# The Cloud Storage bucket holding the permanent copy of the data folder (same
# folders as data/). "pst sync" copies between the two. Made by Terraform
# (infra/storage.tf). Set PST_DATA_BUCKET to use another bucket.
DATA_BUCKET = os.environ.get("PST_DATA_BUCKET", "gs://ca-pol-econ-data")

# Where "pst export" writes the JSON files the site is built from. Generated,
# so not kept in git.
WEB_DATA_FOLDER = REPOSITORY_ROOT / "web" / "data"


# --- Talking to Statistics Canada -------------------------------------------

# Statistics Canada's data API (the "Web Data Service"). Free, no key needed.
STATCAN_API_URL = "https://www150.statcan.gc.ca/t1/wds/rest"

# How long to wait for a server before giving up on a request.
HTTP_TIMEOUT_SECONDS = 60

# How many times to try a request before reporting a failure.
HTTP_MAX_ATTEMPTS = 3

# How long to wait before the second attempt. The wait doubles before each
# later attempt: with these settings, 5 seconds and then 10.
HTTP_RETRY_WAIT_SECONDS = 5

# How we identify ourselves to servers. Deliberately generic: no personal details.
USER_AGENT = "public_spend_tracker/0.1"

# The encryption key-exchange method used when connecting: we offer only one.
#
# Why only one: newer Python versions (with OpenSSL 3.5 and later) also offer a
# "post-quantum" method by default, which makes the first connection message
# larger. Statistics Canada's servers sometimes never answered that larger
# message, so about one connection in three hung until it timed out.
#
# Why P-256 ("prime256v1"): it is the method every web server supports. We first
# offered X25519, but in November 2026 Statistics Canada's servers stopped
# accepting it and every connection failed ("wrong curve").
TLS_KEY_EXCHANGE = "prime256v1"


# --- The Statistics Canada tables we use ------------------------------------

# Language codes Statistics Canada uses in its download links.
ENGLISH = "en"
FRENCH = "fr"


@dataclass(frozen=True)
class StatCanTable:
    """One Statistics Canada table we download, and why we need it.

    product_id  Statistics Canada's 8-digit table number. The table shown on
                their website as 10-10-0005-01 has product_id "10100005".
    name        Our short name for the table, used in logs and later in
                dataset names.
    purpose     Plain-English reason we use the table.
    languages   Which language versions to download. Spending tables need both,
                because they give us the official French names of functions
                and governments. Context tables (inflation, population, GDP)
                are numbers we label ourselves, so English is enough.
    dimensions  The table's own columns, in the order they appear: each one's
                name exactly as Statistics Canada publishes it in English, and
                the short name we use for it. Every table also has the standard
                columns all Statistics Canada tables share (date, place,
                value...), so only the columns in between are listed here.
                If Statistics Canada changes these, the build stops.
    """

    product_id: str
    name: str
    purpose: str
    languages: tuple[str, ...]
    dimensions: tuple[tuple[str, str], ...] = ()


STATCAN_TABLES: tuple[StatCanTable, ...] = (
    StatCanTable(
        product_id="10100005",
        name="cofog_consolidated",
        purpose="Canada combined and province-wide spending by function",
        languages=(ENGLISH, FRENCH),
        dimensions=(
            ("Public sector components", "component"),
            ("Canadian Classification of Functions of Government (CCOFOG)", "function"),
        ),
    ),
    StatCanTable(
        product_id="10100024",
        name="cofog_by_component",
        purpose="Federal and provincial-government-only spending by function",
        languages=(ENGLISH, FRENCH),
        dimensions=(
            ("Public sector components", "component"),
            ("Canadian Classification of Functions of Government (CCOFOG)", "function"),
        ),
    ),
    StatCanTable(
        product_id="10100020",
        name="gfs_municipal",
        purpose="Transfers received by municipalities (the municipal bucket)",
        languages=(ENGLISH, FRENCH),
        dimensions=(
            ("Public sector components", "component"),
            ("Display value", "display_value"),
            ("Statement of operations and balance sheet", "gfs_item"),
        ),
    ),
    StatCanTable(
        product_id="18100004",
        name="cpi_monthly",
        purpose="Consumer price index, to show spending in real dollars",
        languages=(ENGLISH,),
        dimensions=(("Products and product groups", "product"),),
    ),
    StatCanTable(
        product_id="17100009",
        name="population_quarterly",
        purpose="Population, to show spending per person",
        languages=(ENGLISH,),
    ),
    StatCanTable(
        product_id="36100104",
        name="gdp_national_quarterly",
        purpose="National GDP, to show spending as a share of the economy",
        languages=(ENGLISH,),
        dimensions=(
            ("Prices", "prices"),
            ("Seasonal adjustment", "seasonal_adjustment"),
            ("Estimates", "estimate"),
        ),
    ),
    StatCanTable(
        product_id="36100222",
        name="gdp_provincial_annual",
        purpose="Provincial and territorial GDP, to show spending as a share of the economy",
        languages=(ENGLISH,),
        dimensions=(
            ("Prices", "prices"),
            ("Estimates", "estimate"),
        ),
    ),
)


# --- Other published files we use ------------------------------------------
#
# Files published at a fixed address, recognised as new when their contents
# change (see extract/published.py): Elections Canada's riding boundaries and
# results, and Natural Resources Canada's outline of Canada's land.

# Our names for their publishers, used in folder names and source IDs.
ELECTIONS_SOURCE = "elections"
NRCAN_SOURCE = "nrcan"

# Language code for a file that has both English and French in it.
ENGLISH_AND_FRENCH = f"{ENGLISH},{FRENCH}"

# The licences our sources are published under, as recorded in manifests.
OPEN_GOVERNMENT_LICENCE = "Open Government Licence - Canada"
OPEN_GOVERNMENT_LICENCE_URL = "https://open.canada.ca/en/open-government-licence-canada"
ELECTIONS_CANADA_TERMS = (
    "Elections Canada terms and conditions: non-commercial reproduction allowed with "
    "attribution; commercial redistribution needs written permission"
)
ELECTIONS_CANADA_TERMS_URL = (
    "https://www.elections.ca/content.aspx?section=pri&document=index&lang=e"
)


@dataclass(frozen=True)
class PublishedFile:
    """One file we download from a publisher's website, and why we need it.

    These publishers have no API that reports release dates, so a new release
    is recognised by a change in the file's contents (see extract/published.py).

    name             Our short name for the file, used in folder names, logs
                     and as the name of its staged dataset, if it has one.
    source           Our name for the publisher: ELECTIONS_SOURCE or NRCAN_SOURCE.
    publisher        The publisher's name, as the site shows it.
    purpose          Plain-English reason we use the file.
    title_en         The file's official title, in English and French, as
    title_fr         the listing page gives it.
    url              Where the file is downloaded from.
    listing_url      The page that lists the file and states its licence.
    listing_url_fr   The same page in French.
    licence          The licence it is published under (see the constants above).
    licence_url      Where that licence is written down.
    language         ENGLISH, FRENCH or ENGLISH_AND_FRENCH.
    """

    name: str
    source: str
    publisher: str
    purpose: str
    title_en: str
    title_fr: str
    url: str
    listing_url: str
    listing_url_fr: str
    licence: str
    licence_url: str
    language: str

    @property
    def source_id(self) -> str:
        """Our ID for the file as a source, e.g. "elections-ge45_results_by_candidate"."""
        return f"{self.source}-{self.name}"


# Official results of the 45th general election (28 April 2025).
#
# Licence note (November 2026): Elections Canada put the official results of
# the 42nd, 43rd and 44th general elections on open.canada.ca under the Open
# Government Licence, but the 45th's are so far only on elections.ca, under its
# own non-commercial terms. We use them on the assumption they will be posted
# under the Open Government Licence like the others; when they are, switch
# these entries to the open.canada.ca copy.
GE45_RESULTS_URL = "https://www.elections.ca/res/rep/off/ovrGE45/62/data_donnees"
GE45_RESULTS_PAGE = "https://www.elections.ca/res/rep/off/ovrGE45/home.html"
GE45_RESULTS_PAGE_FR = "https://www.elections.ca/res/rep/off/ovrGE45/accueil.html"
GE45_TITLE_EN = "45th General Election: Official Voting Results"
GE45_TITLE_FR = "45e élection générale : Résultats officiels du scrutin"

# The riding boundaries, listed on open.canada.ca (English and French).
FEDERAL_ELECTORAL_DISTRICTS_DATASET = "18bf3ea7-1940-46ec-af52-9ba3f77ed708"

ELECTIONS_FILES: tuple[PublishedFile, ...] = (
    PublishedFile(
        source=ELECTIONS_SOURCE,
        publisher="Elections Canada",
        name="federal_electoral_districts",
        purpose="Boundaries of the 343 federal ridings (2023 Representation Order), for the map",
        title_en="Federal Electoral Districts - Canada 2023",
        title_fr="Circonscriptions fédérales - Canada 2023",
        url="https://www.elections.ca/res/cir/mapsCorner/edb/FederalElectoralDistricts_SHP.zip",
        listing_url=f"https://open.canada.ca/data/en/dataset/{FEDERAL_ELECTORAL_DISTRICTS_DATASET}",
        listing_url_fr=f"https://ouvert.canada.ca/data/fr/dataset/{FEDERAL_ELECTORAL_DISTRICTS_DATASET}",
        licence=OPEN_GOVERNMENT_LICENCE,
        licence_url=OPEN_GOVERNMENT_LICENCE_URL,
        language=ENGLISH_AND_FRENCH,
    ),
    PublishedFile(
        source=ELECTIONS_SOURCE,
        publisher="Elections Canada",
        name="ge45_results_by_district",
        purpose="2025 election: electors, ballots cast and turnout in each riding",
        title_en=f"{GE45_TITLE_EN} - Table 11: Voting results by electoral district",
        title_fr=f"{GE45_TITLE_FR} - Tableau 11 : Résultats du scrutin par circonscription",
        url=f"{GE45_RESULTS_URL}/table_tableau11.csv",
        listing_url=GE45_RESULTS_PAGE,
        listing_url_fr=GE45_RESULTS_PAGE_FR,
        licence=ELECTIONS_CANADA_TERMS,
        licence_url=ELECTIONS_CANADA_TERMS_URL,
        language=ENGLISH_AND_FRENCH,
    ),
    PublishedFile(
        source=ELECTIONS_SOURCE,
        publisher="Elections Canada",
        name="ge45_results_by_candidate",
        purpose="2025 election: votes for every candidate in each riding, and who was elected",
        title_en=(
            f"{GE45_TITLE_EN} - Table 12: List of candidates by electoral district "
            "and individual results"
        ),
        title_fr=(
            f"{GE45_TITLE_FR} - Tableau 12 : Liste des candidats par circonscription "
            "et résultats individuels"
        ),
        url=f"{GE45_RESULTS_URL}/table_tableau12.csv",
        listing_url=GE45_RESULTS_PAGE,
        listing_url_fr=GE45_RESULTS_PAGE_FR,
        licence=ELECTIONS_CANADA_TERMS,
        licence_url=ELECTIONS_CANADA_TERMS_URL,
        language=ENGLISH_AND_FRENCH,
    ),
)


# Canada's land, to cut the ridings' legal boundaries (which take in Hudson Bay,
# the Arctic waters and the sea) back to the shoreline for the site's map.
# The 1:1,000,000 scale keeps city shorelines (Vancouver, Halifax) recognisable.
ATLAS_1M_DATASET = "fec926ca-25ad-5c92-a9a7-6009c21d17b3"
LAND_OUTLINE_FILE = PublishedFile(
    name="land_outline",
    source=NRCAN_SOURCE,
    publisher="Natural Resources Canada",
    purpose="Canada's land and coastline, to cut the riding map back to the shore",
    title_en="Atlas of Canada National Scale Data 1:1,000,000 - Boundary Polygons",
    title_fr="Données de l'Atlas du Canada à l'échelle nationale de 1/1 000 000 - "
    "Limites (polygones)",
    url="https://ftp.geogratis.gc.ca/pub/nrcan_rncan/vector/framework_cadre/"
    "Atlas_of_Canada_1M/boundary/AC_1M_BoundaryPolygons.shp.zip",
    listing_url=f"https://open.canada.ca/data/en/dataset/{ATLAS_1M_DATASET}",
    listing_url_fr=f"https://ouvert.canada.ca/data/fr/dataset/{ATLAS_1M_DATASET}",
    licence=OPEN_GOVERNMENT_LICENCE,
    licence_url=OPEN_GOVERNMENT_LICENCE_URL,
    language=ENGLISH_AND_FRENCH,
)

# Every published file we download.
PUBLISHED_FILES: tuple[PublishedFile, ...] = (*ELECTIONS_FILES, LAND_OUTLINE_FILE)


# --- News sources ------------------------------------------------------------
#
# News is used as citations and as private research material, never reproduced:
# the site shows only what a citation needs (title, date, publisher, type,
# link), and the full pages stay in the private bucket (see docs/PLAN.md, "News
# and citations"). extract/news.py downloads them.

# How a source's articles may be used. CITE_ONLY: title, date, publisher, type
# and link may be shown; excerpts and text may not.
CITE_ONLY = "cite_only"

# How a source's list of articles is read. One reader per access method, in
# extract/news.py.
CANADA_NEWS_API_READER = "canada_news_api"

# Canada.ca's terms, which cover its news (checked November 2026). They are not
# the Open Government Licence.
CANADA_CA_TERMS = (
    "Canada.ca terms and conditions: non-commercial reproduction allowed with credit; "
    "commercial redistribution needs written permission"
)
CANADA_CA_TERMS_URL = "https://www.canada.ca/en/transparency/terms.html"

# Canada.ca's news API: the list behind the news pages of every department.
# Free, no key needed. One call returns a type's whole history (27,919 English
# news releases back to 21 November 2016, in November 2026).
CANADA_NEWS_API_URL = "https://api.io.canada.ca/io-server/gc/news"

# The kinds of Canada.ca news we keep, as the news API names them. (It also has
# statements, media advisories and speeches, which we leave out.)
NEWS_RELEASES = "newsreleases"
BACKGROUNDERS = "backgrounders"

# The most articles one listing call may return. Far more than a type's whole
# history, so a full listing is never cut short; the extractor stops with an
# error if a listing ever reaches it.
NEWS_LISTING_LIMIT = 100_000

# How many days before the newest article we hold a weekly listing starts, so
# an article published late on that day is not missed. Duplicates are dropped.
NEWS_LISTING_OVERLAP_DAYS = 1

# Pause between downloading two pages, to keep our load on the publisher's site
# light. Our own choice: Canada.ca sets no crawl delay (robots.txt, November 2026),
# but with half a second it stopped answering for a while after about 600 pages.
NEWS_PAGE_WAIT_SECONDS = 1

# How many pages go into one stored batch. A batch is saved only once all its
# pages are in, so an interrupted download loses at most this many pages
# (at 1 second a page, a couple of minutes' work).
NEWS_PAGES_PER_BATCH = 100

# The weekly news download ("pst extract --news", run on Mondays by GitHub)
# only fetches pages of articles published in the last NEWS_RECENT_DAYS days:
# the new week's articles, and any the last few runs missed. Older pages are
# left to "pst backfill-news". It also stops at NEWS_PAGES_PER_RUN pages, so a
# scheduled run never takes hours. "pst backfill-news" has neither limit.
NEWS_RECENT_DAYS = 30
NEWS_PAGES_PER_RUN = 2_000

# How many times a page that could not be saved (gone, refused or not an
# article) is tried, in separate runs, before we stop asking for it.
NEWS_PAGE_ATTEMPTS = 3

# When a page gets no answer (or a server error) even after the usual retries,
# the site may have stopped answering us for a while. The run pauses this long,
# then asks for the same page again; after this many pauses in a row without an
# answer, it saves what it has and stops.
NEWS_COOL_DOWN_SECONDS = 20 * 60
NEWS_COOL_DOWNS = 5
# The weekly download gives up sooner, so it fits in a scheduled run: the
# pages it misses are tried again the next week.
NEWS_WEEKLY_COOL_DOWNS = 1

# After this many pages in a row arrive as something other than an article
# (for example a maintenance page), the site is taken to be down: the run saves
# what it has and stops.
NEWS_NOT_ARTICLES_IN_A_ROW = 5


@dataclass(frozen=True)
class NewsSource:
    """One source of news articles, and the rules for using them.

    name         Our short name, used in folder names, logs and as its source ID.
    publisher    The publisher's name, as its site shows it.
    purpose      Plain-English reason we use it.
    title_en     What it is called, in English and French, as our list of
    title_fr     sources shows it.
    home_url     Its news page for readers, in English and French.
    home_url_fr
    reader       How its list of articles is read, e.g. CANADA_NEWS_API_READER.
    listing_url  Where that list comes from.
    page_host    The only web host its article pages may come from.
    types        The kinds of articles we keep, in the reader's own words.
    languages    The languages we download. Add FRENCH to also download the
                 French list and pages (the French site then has French titles).
    licence      The terms it is published under.
    licence_url  Where those terms are written down.
    reuse        How its articles may be used: CITE_ONLY.
    history_starts  No article is older than this: the build stops if one
                 seems to be (a sign of a misread date).
    """

    name: str
    publisher: str
    purpose: str
    title_en: str
    title_fr: str
    home_url: str
    home_url_fr: str
    reader: str
    listing_url: str
    page_host: str
    types: tuple[str, ...]
    languages: tuple[str, ...]
    licence: str
    licence_url: str
    reuse: str
    history_starts: date


CANADA_NEWS = NewsSource(
    name="canada_news",
    publisher="Government of Canada",
    purpose="Federal announcements, cited by title and link, and kept privately for research",
    title_en="Government of Canada news releases and backgrounders",
    title_fr="Communiqués et documents d'information du gouvernement du Canada",
    home_url="https://www.canada.ca/en/news.html",
    home_url_fr="https://www.canada.ca/fr/nouvelles.html",
    reader=CANADA_NEWS_API_READER,
    listing_url=CANADA_NEWS_API_URL,
    page_host="www.canada.ca",
    types=(NEWS_RELEASES, BACKGROUNDERS),
    languages=(ENGLISH,),  # English only for now; add FRENCH for French too
    licence=CANADA_CA_TERMS,
    licence_url=CANADA_CA_TERMS_URL,
    reuse=CITE_ONLY,
    history_starts=date(2016, 1, 1),  # the news API begins on 21 November 2016
)

# Every news source we download.
NEWS_SOURCES: tuple[NewsSource, ...] = (CANADA_NEWS,)


# Name of the staged dataset holding the riding boundaries' names and numbers.
RIDING_BOUNDARIES_DATASET = "federal_electoral_districts"

# How many ridings the 2023 Representation Order created. The build stops if
# the boundary file or a general election's results have a different number.
RIDING_COUNT = 343

# The first two digits of a riding's number are its province or territory's
# Standard Geographical Classification code (Statistics Canada's code for it):
# 35105 is in Ontario (35). This is each code's jurisdiction (see JURISDICTIONS).
JURISDICTION_BY_GEOGRAPHIC_CODE = {
    "10": "nl", "11": "pe", "12": "ns", "13": "nb", "24": "qc", "35": "on", "46": "mb",
    "47": "sk", "48": "ab", "59": "bc", "60": "yt", "61": "nt", "62": "nu",
}  # fmt: skip


@dataclass(frozen=True)
class Election:
    """One federal election whose official results we use.

    code               Our short ID, used in the data and page addresses.
    name_en, name_fr   Its name in English and French.
    voting_day         The day of the vote.
    general            True for a general election (every riding votes),
                       False for a by-election (a few ridings).
    districts_dataset  The staged datasets holding its results by riding
    candidates_dataset and by candidate (see ELECTIONS_FILES).
    """

    code: str
    name_en: str
    name_fr: str
    voting_day: date
    general: bool
    districts_dataset: str
    candidates_dataset: str


ELECTIONS: tuple[Election, ...] = (
    Election(
        code="ge45",
        name_en="45th general election",
        name_fr="45e élection générale",
        voting_day=date(2025, 4, 28),
        general=True,
        districts_dataset="ge45_results_by_district",
        candidates_dataset="ge45_results_by_candidate",
    ),
)


@dataclass(frozen=True)
class Party:
    """A party (or Independent, or No affiliation) a candidate can stand for.

    code      Our ID, used in the data and page addresses, e.g. "ndp".
    label     Exactly how Elections Canada's results write it, after the
              candidate's name: "Paul Connors Liberal/Libéral". English, then
              French. The part before "/" is the English name, the part after
              the French one.
    short_en  A short name for tight spaces such as legends, e.g. "NDP".
    short_fr  The same in French, e.g. "NPD".

    If a results file names a party not listed here, the build stops and says
    which, so a new party is added on purpose rather than guessed at.
    """

    code: str
    label: str
    short_en: str
    short_fr: str

    @property
    def name_en(self) -> str:
        return self.label.split("/")[0]

    @property
    def name_fr(self) -> str:
        return self.label.split("/")[1]


# Every label in the 2025 general election's results, largest parties first.
PARTIES: tuple[Party, ...] = (
    Party("liberal", "Liberal/Libéral", "Liberal", "Libéral"),
    Party("conservative", "Conservative/Conservateur", "Conservative", "Conservateur"),
    Party("bloc", "Bloc Québécois/Bloc Québécois", "Bloc", "Bloc"),
    Party("ndp", "NDP-New Democratic Party/NPD-Nouveau Parti démocratique", "NDP", "NPD"),
    Party("green", "Green Party/Parti Vert", "Green", "Vert"),
    Party("ppc", "People's Party - PPC/Parti populaire - PPC", "PPC", "PPC"),
    Party("christian_heritage", "Christian Heritage Party/Parti de l'Héritage Chrétien",
          "Christian Heritage", "Héritage chrétien"),
    Party("communist", "Communist/Communiste", "Communist", "Communiste"),
    Party("marxist_leninist", "Marxist-Leninist/Marxiste-Léniniste",
          "Marxist-Leninist", "Marxiste-léniniste"),
    Party("libertarian", "Libertarian/Libertarien", "Libertarian", "Libertarien"),
    Party("canadian_future", "Canadian Future Party/Parti Avenir Canadien",
          "Canadian Future", "Avenir canadien"),
    Party("centrist", "Centrist/Centriste", "Centrist", "Centriste"),
    Party("united", "United Party of Canada (UP)/Parti Uni du Canada (UP)", "United", "Uni"),
    Party("rhinoceros", "Parti Rhinocéros Party/Parti Rhinocéros Party",
          "Rhinoceros", "Rhinocéros"),
    Party("animal_protection", "Animal Protection Party/Parti Protection Animaux",
          "Animal Protection", "Protection animaux"),
    Party("marijuana", "Marijuana Party/Parti Marijuana", "Marijuana", "Marijuana"),
    Party("independent", "Independent/Indépendant(e)", "Independent", "Indépendant(e)"),
    Party("no_affiliation", "No Affiliation/Aucune appartenance",
          "No affiliation", "Aucune appartenance"),
)  # fmt: skip


# --- The governments we cover -----------------------------------------------

# Kinds of jurisdiction.
COUNTRY = "country"
PROVINCE = "province"
TERRITORY = "territory"


@dataclass(frozen=True)
class Jurisdiction:
    """One place whose governments we cover.

    code          Our two-letter code, the same as the postal abbreviation and
                  the page address (/en/governments/on). "ca" is Canada as a
                  whole: the federal government, all governments combined, or
                  all provinces and territories combined, depending on the view.
    kind          COUNTRY, PROVINCE or TERRITORY.
    statcan_name  The place's English name in Statistics Canada's files. Places
                  are matched by name because Statistics Canada's place IDs
                  differ between tables (some use 2016 boundaries, some 2021).
    cpi_place     The place whose consumer price index we use. Provinces have
                  their own; the territories use their capital city.
    """

    code: str
    kind: str
    statcan_name: str
    cpi_place: str


# In Statistics Canada's usual order: east to west, then the territories.
JURISDICTIONS: tuple[Jurisdiction, ...] = (
    Jurisdiction("ca", COUNTRY, "Canada", "Canada"),
    Jurisdiction("nl", PROVINCE, "Newfoundland and Labrador", "Newfoundland and Labrador"),
    Jurisdiction("pe", PROVINCE, "Prince Edward Island", "Prince Edward Island"),
    Jurisdiction("ns", PROVINCE, "Nova Scotia", "Nova Scotia"),
    Jurisdiction("nb", PROVINCE, "New Brunswick", "New Brunswick"),
    Jurisdiction("qc", PROVINCE, "Quebec", "Quebec"),
    Jurisdiction("on", PROVINCE, "Ontario", "Ontario"),
    Jurisdiction("mb", PROVINCE, "Manitoba", "Manitoba"),
    Jurisdiction("sk", PROVINCE, "Saskatchewan", "Saskatchewan"),
    Jurisdiction("ab", PROVINCE, "Alberta", "Alberta"),
    Jurisdiction("bc", PROVINCE, "British Columbia", "British Columbia"),
    Jurisdiction("yt", TERRITORY, "Yukon", "Whitehorse, Yukon"),
    Jurisdiction("nt", TERRITORY, "Northwest Territories", "Yellowknife, Northwest Territories"),
    Jurisdiction("nu", TERRITORY, "Nunavut", "Iqaluit, Nunavut"),
)


# --- Research data -----------------------------------------------------------
#
# Data for the owner's own research (see docs/PLAN.md), not for the public
# site. It has its own commands ("pst research-extract", "pst research-build"),
# its own folder (data/research/, see paths.research_root) and its own
# database (research.duckdb), so the site's build, export and API never carry
# it. "pst sync" leaves the folder out: the files are large and the daily
# GitHub run does not need them.

# Statistics Canada's Canadian International Merchandise Trade (CIMT) files:
# one zip per year and flow, each holding every month's trade by HS code,
# country, province and US state, plus the code names with the months each
# name applied (the newest file carries the whole history). Each year's file
# is a published file of its own: past years change rarely, the current year
# every month.
CIMT_SOURCE = "statcan_cimt"
CIMT_PUBLISHER = "Statistics Canada"
CIMT_URL = "https://www150.statcan.gc.ca/n1/pub/71-607-x/2021004/zip"
CIMT_PAGE = "https://www150.statcan.gc.ca/n1/pub/71-607-x/71-607-x2021004-eng.htm"
CIMT_PAGE_FR = "https://www150.statcan.gc.ca/n1/pub/71-607-x/71-607-x2021004-fra.htm"
# The first year we use (the owner's choice): several years before the 2018
# US steel and aluminum tariffs, and before the 2017 and 2022 HS revisions.
CIMT_FIRST_YEAR = 2012

# The two flows. Imports are coded at 10 digits (the first 8 are the Customs
# Tariff item); domestic exports (goods made in Canada) at 8 digits, in the
# Canadian Export Classification, a different system with its own names.
IMPORTS = "imports"
DOMESTIC_EXPORTS = "domestic_exports"


@dataclass(frozen=True)
class CimtFlow:
    """What differs between the import and export files.

    flow         IMPORTS or DOMESTIC_EXPORTS.
    file_part    The flow's part of the zip's name: CIMT-CICM_<file_part>_<year>.zip
    trade_file   The start of the trade file's name inside the zip, e.g. "ODPFN014".
    code_digits  How many digits its codes have: 10 for imports, 8 for exports.
    name_files   The code-name files inside the zip, by code length.
    """

    flow: str
    file_part: str
    trade_file: str
    code_digits: int
    name_files: tuple[tuple[int, str], ...]


CIMT_FLOWS: tuple[CimtFlow, ...] = (
    CimtFlow(IMPORTS, "Imp", "ODPFN014", 10, ((6, "ODPF_3_HS6MDesc"), (10, "ODPF_1_HS10Desc"))),
    CimtFlow(
        DOMESTIC_EXPORTS, "Dom_Exp", "ODPFN016", 8, ((6, "ODPF_4_HS6XDesc"), (8, "ODPF_2_HS8Desc"))
    ),
)


def cimt_file(flow: CimtFlow, year: int) -> PublishedFile:
    """One year's CIMT file for one flow, e.g. cimt_imports_2019."""
    label = "imports" if flow.flow == IMPORTS else "domestic exports"
    return PublishedFile(
        name=f"cimt_{flow.flow}_{year}",
        source=CIMT_SOURCE,
        publisher=CIMT_PUBLISHER,
        purpose=f"Canada's {label} in {year}, every month, by HS code, country and province",
        title_en=f"Canadian International Merchandise Trade by HS, {label}, {year}",
        title_fr=f"Commerce international de marchandises du Canada par SH, {year}",
        url=f"{CIMT_URL}/CIMT-CICM_{flow.file_part}_{year}.zip",
        listing_url=CIMT_PAGE,
        listing_url_fr=CIMT_PAGE_FR,
        licence=OPEN_GOVERNMENT_LICENCE,
        licence_url=OPEN_GOVERNMENT_LICENCE_URL,
        language=ENGLISH_AND_FRENCH,
    )


def cimt_files(last_year: int | None = None) -> tuple[PublishedFile, ...]:
    """Every CIMT file, from CIMT_FIRST_YEAR to last_year (this year by default).

    The current year's file appears a few months into the year; until then the
    extractor reports it as not published yet.
    """
    last_year = last_year or date.today().year
    return tuple(
        cimt_file(flow, year)
        for flow in CIMT_FLOWS
        for year in range(CIMT_FIRST_YEAR, last_year + 1)
    )


def cimt_flow_of(source_file: PublishedFile) -> tuple[CimtFlow, int]:
    """The flow and year of a CIMT file, from its name."""
    for flow in CIMT_FLOWS:
        prefix = f"cimt_{flow.flow}_"
        if source_file.name.startswith(prefix):
            return flow, int(source_file.name.removeprefix(prefix))
    raise ValueError(f"{source_file.name} is not a CIMT file")


# Product groups the code-continuity table reports on, by HS chapter (the
# first two digits). "all" covers every product.
ALL_PRODUCTS = "all"
PRODUCT_GROUPS: dict[str, tuple[str, ...]] = {
    ALL_PRODUCTS: (),
    "steel_aluminum": ("72", "73", "76"),
    "wood": ("44",),
}


# --- Research data: Statistics Canada tables ----------------------------------
#
# Statistics Canada data tables for the owner's research (see "Research data"
# above), downloaded the same way as the site's tables (extract/statcan.py)
# but into data/research/raw/. Each download is the whole table, so it always
# goes back as far as Statistics Canada publishes it.

# The name "pst research-extract --only" knows them by.
STATCAN_RESEARCH_SOURCE = "statcan_tables"

RESEARCH_STATCAN_TABLES: tuple[StatCanTable, ...] = (
    StatCanTable(
        product_id="12100011",
        name="trade_by_partner_monthly",
        purpose="Canada's merchandise trade with its principal partners, monthly, from 1997",
        languages=(ENGLISH,),
        dimensions=(
            ("Trade", "trade"),
            ("Basis", "basis"),
            ("Seasonal adjustment", "seasonal_adjustment"),
            ("Principal trading partners", "partner"),
        ),
    ),
    StatCanTable(
        product_id="36100007",
        name="services_trade_by_country_annual",
        purpose="Canada's trade in services by category and country, yearly, from 1990",
        languages=(ENGLISH,),
        dimensions=(
            ("Services by category and by trade", "category"),
            ("Countries or regions", "country"),
        ),
    ),
    StatCanTable(
        product_id="12100175",
        name="trade_by_province_monthly",
        purpose=(
            "Canada's merchandise trade by province, product section and principal partner, "
            "monthly, from 1997"
        ),
        languages=(ENGLISH,),
        dimensions=(
            ("Trade", "trade"),
            ("North American Product Classification System (NAPCS)", "product"),
            ("Principal trading partners", "partner"),
        ),
    ),
)


def statcan_table(name: str) -> StatCanTable:
    """The site's or research's Statistics Canada table with this name."""
    for table in (*STATCAN_TABLES, *RESEARCH_STATCAN_TABLES):
        if table.name == name:
            return table
    raise KeyError(f"No Statistics Canada table is named {name!r} in settings")


# --- Research data: trade documents -------------------------------------------
#
# The official documents behind US tariffs on Canadian goods and Canada's
# counter-tariffs, for the owner's research (see "Research data" above): the
# Federal Register, the Canada Gazette, the US tariff schedule's Chapter 99 and
# CBP's lists of Canadian energy products. Downloaded by "pst research-extract"
# into data/research/raw/, never into the site's data.

# The first day we collect documents from: the 2018 US steel and aluminum
# tariffs were the first measures of the dispute (owner's choice).
TRADE_DOCUMENTS_START = date(2018, 1, 1)

# US government works are in the public domain (17 U.S.C. 105).
US_PUBLIC_DOMAIN = "US government work: public domain (17 U.S.C. 105)"
US_PUBLIC_DOMAIN_URL = "https://www.copyright.gov/title17/92chap1.html#105"

# The Federal Register's public API. Free, no key needed.
FEDERAL_REGISTER_SOURCE = "federal_register"
FEDERAL_REGISTER_TABLE = "documents"
FEDERAL_REGISTER_API_URL = "https://www.federalregister.gov/api/v1/documents.json"
FEDERAL_REGISTER_HOME = "https://www.federalregister.gov"

# Which documents: everything published by these agencies (their names as the
# API's "agencies" condition takes them), plus every presidential document
# (executive orders, proclamations, memoranda), since most tariff actions are
# proclamations. About 2,000 documents a year.
FEDERAL_REGISTER_TRADE_AGENCIES: tuple[str, ...] = (
    "trade-representative-office-of-united-states",
    "u-s-customs-and-border-protection",
    "international-trade-administration",
    "international-trade-commission",
    "industry-and-security-bureau",
    "foreign-trade-zones-board",
)

# The details we ask the API for about each document.
FEDERAL_REGISTER_FIELDS: tuple[str, ...] = (
    "document_number", "title", "type", "subtype", "abstract", "action", "agencies",
    "publication_date", "effective_on", "comments_close_on", "signing_date", "docket_ids",
    "regulation_id_numbers", "cfr_references", "executive_order_number", "proclamation_number",
    "presidential_document_number", "citation", "start_page", "end_page", "significant",
    "html_url", "pdf_url", "full_text_xml_url", "correction_of", "corrections",
)  # fmt: skip

# The API returns at most this many documents per page of results.
FEDERAL_REGISTER_PAGE_SIZE = 1000

# A month's list is asked for again on every run until the month is this many
# days old, to pick up documents added late (and corrected details).
FEDERAL_REGISTER_RELIST_DAYS = 62

# Pause between two document downloads, to keep our load light (our choice;
# the API states no limit).
FEDERAL_REGISTER_WAIT_SECONDS = 0.2

# The Canada Gazette: no API, so its yearly index pages, each issue's table of
# contents, and every page the contents link to are downloaded. Every item in
# Parts I and II is kept (not just trade), so new topics need no new download.
CANADA_GAZETTE_SOURCE = "canada_gazette"
CANADA_GAZETTE_TABLE = "issues"
CANADA_GAZETTE_HOME = "https://gazette.gc.ca"
CANADA_GAZETTE_YEAR_INDEX = "https://gazette.gc.ca/rp-pr/p{part}/{year}/index-eng.html"
CANADA_GAZETTE_PARTS: tuple[int, ...] = (1, 2)

# Pause between two Gazette pages (the same as the old govt_policy collector).
CANADA_GAZETTE_WAIT_SECONDS = 0.5

# How many times a document or page that could not be saved is tried, in
# separate runs, before we stop asking for it (Federal Register and Gazette).
TRADE_DOCUMENT_ATTEMPTS = 3

# The US tariff schedule (HTSUS), from the US International Trade Commission.
# Each release's Chapter 99 (the temporary duties: Section 232, 301, 338,
# IEEPA...) is kept as the PDF it is published as; there is no XML. A release
# is stored under the date it took effect (its "start date"), e.g.
# data/research/raw/source=usitc_hts/table=chapter_99/release=2026-11-10/.
USITC_HTS_SOURCE = "usitc_hts"
USITC_HTS_TABLE = "chapter_99"
USITC_HTS_RELEASES_URL = "https://hts.usitc.gov/reststop/releaseList"
USITC_HTS_FILE_URL = "https://hts.usitc.gov/reststop/file?release={release}&filename=Chapter%2099"
USITC_HTS_HOME = "https://hts.usitc.gov"

# Every PDF starts with these bytes.
PDF_SIGNATURE = b"%PDF"

# USITC's list of HTS releases, kept as a published file: it is how the
# extractor knows which releases exist, and their names and dates.
USITC_HTS_RELEASE_LIST = PublishedFile(
    name="release_list",
    source=USITC_HTS_SOURCE,
    publisher="US International Trade Commission",
    purpose="Which releases of the US tariff schedule exist, with their dates",
    title_en="Harmonized Tariff Schedule of the United States: list of releases",
    title_fr="Harmonized Tariff Schedule of the United States: list of releases",
    url=USITC_HTS_RELEASES_URL,
    listing_url=USITC_HTS_HOME,
    listing_url_fr=USITC_HTS_HOME,
    licence=US_PUBLIC_DOMAIN,
    licence_url=US_PUBLIC_DOMAIN_URL,
    language=ENGLISH,
)

# CBP's lists of energy and energy resources of Canada that paid the 10% IEEPA
# rate instead of 25-35% (heading 9903.01.13), each attached to a CSMS bulletin.
# Each list fully replaced the one before.
CBP_SOURCE = "cbp_csms"
CBP_PUBLISHER = "US Customs and Border Protection"


def _cbp_energy_list(name: str, csms: str, issued: str, bulletin: str, url: str) -> PublishedFile:
    """One of CBP's energy lists, as a published file."""
    return PublishedFile(
        name=name,
        source=CBP_SOURCE,
        publisher=CBP_PUBLISHER,
        purpose=f"Canadian energy products at the 10% IEEPA rate, CSMS #{csms} ({issued})",
        title_en=f"Energy and Energy Resources from Canada, CSMS #{csms} attachment ({issued})",
        title_fr=f"Energy and Energy Resources from Canada, CSMS #{csms} attachment ({issued})",
        url=url,
        listing_url=bulletin,
        listing_url_fr=bulletin,
        licence=US_PUBLIC_DOMAIN,
        licence_url=US_PUBLIC_DOMAIN_URL,
        language=ENGLISH,
    )


_CBP_ATTACHMENTS = "https://content.govdelivery.com/attachments/USDHSCBP/2025"
CBP_ENERGY_LISTS: tuple[PublishedFile, ...] = (
    _cbp_energy_list(
        "ieepa_canada_energy_2025_03_19", "64472173", "2025-03-19",
        "https://content.govdelivery.com/bulletins/gd/USDHSCBP-3d7c46d",
        f"{_CBP_ATTACHMENTS}/03/19/file_attachments/3202125/"
        "Attachment_IEEPA%20Canada%20Energy%20and%20Energy%20Resources.xlsx",
    ),
    _cbp_energy_list(
        "ieepa_canada_energy_2025_03_24", "64514918", "2025-03-24",
        "https://content.govdelivery.com/bulletins/gd/USDHSCBP-3d86b66",
        f"{_CBP_ATTACHMENTS}/03/24/file_attachments/3205963/"
        "Attachment_IEEPA%20Canada%20Energy%20and%20Energy%20Resources%2003.21.2025.xlsx",
    ),
    _cbp_energy_list(
        "ieepa_canada_energy_2025_05_15", "65054354", "2025-05-15",
        "https://content.govdelivery.com/bulletins/gd/USDHSCBP-3e0a692",
        f"{_CBP_ATTACHMENTS}/05/15/file_attachments/3263013/"
        "Attachment_IEEPA%20CA%20Energy%20051425.xlsx",
    ),
)  # fmt: skip


@dataclass(frozen=True)
class DocumentSource:
    """A source of many documents, downloaded in batches (Federal Register, Canada Gazette).

    Like a news source, it has no releases: the build reads every batch, and the
    build manifest records its newest batch.

    name       Our short name (the source's folder name), e.g. "federal_register".
    table      The table folder its batches are in, e.g. "documents".
    publisher  The publisher's name.
    purpose    Plain-English reason we use it.
    title_en   What it is called.
    home_url   Its home page.
    licence    The terms it is published under, and where they are written down.
    licence_url
    """

    name: str
    table: str
    publisher: str
    purpose: str
    title_en: str
    home_url: str
    licence: str
    licence_url: str


FEDERAL_REGISTER_DOCUMENTS = DocumentSource(
    name=FEDERAL_REGISTER_SOURCE,
    table=FEDERAL_REGISTER_TABLE,
    publisher="Office of the Federal Register (US National Archives)",
    purpose="US trade agencies' documents and presidential documents, for tariff research",
    title_en="Federal Register: trade agencies and presidential documents",
    home_url=FEDERAL_REGISTER_HOME,
    licence=US_PUBLIC_DOMAIN,
    licence_url=US_PUBLIC_DOMAIN_URL,
)
CANADA_GAZETTE_ISSUES = DocumentSource(
    name=CANADA_GAZETTE_SOURCE,
    table=CANADA_GAZETTE_TABLE,
    publisher="Canada Gazette, Public Services and Procurement Canada",
    purpose="Every notice, regulation and order in Parts I and II, for tariff research",
    title_en="Canada Gazette, Parts I and II",
    home_url=CANADA_GAZETTE_HOME,
    licence=CANADA_CA_TERMS,
    licence_url=CANADA_CA_TERMS_URL,
)

# Chapter 99 of each US tariff schedule release, as the build manifest cites it
# (extract/usitc_hts.py stores one release folder per HTS release).
USITC_HTS_CHAPTER_99 = PublishedFile(
    name=USITC_HTS_TABLE,
    source=USITC_HTS_SOURCE,
    publisher="US International Trade Commission",
    purpose="The US tariff schedule's temporary duties and the products they cover",
    title_en="Harmonized Tariff Schedule of the United States, Chapter 99",
    title_fr="Harmonized Tariff Schedule of the United States, Chapter 99",
    url=USITC_HTS_FILE_URL,
    listing_url=USITC_HTS_HOME,
    listing_url_fr=USITC_HTS_HOME,
    licence=US_PUBLIC_DOMAIN,
    licence_url=US_PUBLIC_DOMAIN_URL,
    language=ENGLISH,
)

# The text of each Chapter 99 PDF is kept in the research cache, named by the
# PDF's fingerprint, so a build reads each PDF only once (macOS PDFKit is used
# to read them, see transform/hts_text.py). A changed PDF has a new
# fingerprint, so the cache can never be out of date.
HTS_TEXT_CACHE = "hts_chapter_99_text"

# --- Research data: USITC tariff database (downloaded by hand) --------------------
#
# USITC's annual tariff database: one file per year with every 8-digit HTS
# line's normal (MFN) and trade-agreement rates (USMCA included), and the
# dates each version applied. It holds the base rates that the Chapter 99
# duties come on top of (see transform/model_tariffs.py), back to 1997.
#
# usitc.gov refuses downloads by programs ("Access Denied"), so the owner
# downloads each year's zip from USITC_TARIFF_DATABASE_PAGE and unzips it
# into data/research/manual/usitc_tariff_database/, one folder per year
# (e.g. tariff_data_2026/). "pst research-extract" then stores each year's
# text file as a release, dated the day it was downloaded (when the file
# appeared on disk), only if its contents changed. USITC revises the
# previous three years each June, so in July those years should be
# downloaded again; research-extract reminds the owner (see below).
USITC_TARIFF_DATABASE_SOURCE = "usitc_tariff_database"
USITC_TARIFF_DATABASE_PAGE = "https://dataweb.usitc.gov/tariff/annual"
USITC_TARIFF_DATABASE_FIRST_YEAR = 2012  # the same first year as the CIMT trade files

# How USITC asks to be cited; {accessed} is the day the file was downloaded,
# e.g. "November 28, 2026".
USITC_TARIFF_DATABASE_CITATION = (
    "Source: U.S. International Trade Commission's Tariff Database, accessed via DataWeb "
    "(https://dataweb.usitc.gov/) on {accessed}. For official tariff information, however, "
    "please refer to the U.S. Harmonized Tariff Schedule (HTS) available at "
    "https://hts.usitc.gov/."
)

# research-extract reminds the owner to download a new file when the newest
# one is older than this, and, from this month on, to download the previous
# years again if their newest copy is older than this year's revision.
TARIFF_DATABASE_STALE_DAYS = 31
TARIFF_DATABASE_REVISION_MONTH = 6  # USITC revises the previous three years every June
TARIFF_DATABASE_REVISED_YEARS = 3


def usitc_tariff_database_file(year: int) -> PublishedFile:
    """One year's USITC tariff database file, as the build manifest cites it."""
    return PublishedFile(
        name=f"tariff_database_{year}",
        source=USITC_TARIFF_DATABASE_SOURCE,
        publisher="US International Trade Commission",
        purpose=f"Normal (MFN) and trade-agreement tariff rates by 8-digit HTS code, {year}",
        title_en=f"USITC Tariff Database, {year}",
        title_fr=f"USITC Tariff Database, {year}",
        url=USITC_TARIFF_DATABASE_PAGE,
        listing_url=USITC_TARIFF_DATABASE_PAGE,
        listing_url_fr=USITC_TARIFF_DATABASE_PAGE,
        licence=US_PUBLIC_DOMAIN,
        licence_url=US_PUBLIC_DOMAIN_URL,
        language=ENGLISH,
    )


# The research sources "pst research-extract --only" can pick from.
RESEARCH_SOURCES: tuple[str, ...] = (
    CIMT_SOURCE, STATCAN_RESEARCH_SOURCE, FEDERAL_REGISTER_SOURCE, CANADA_GAZETTE_SOURCE,
    USITC_HTS_SOURCE, CBP_SOURCE, USITC_TARIFF_DATABASE_SOURCE,
)  # fmt: skip
