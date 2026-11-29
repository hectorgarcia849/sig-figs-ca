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
