"""Download news articles: each source's list of articles, then every article's page.

For each news source (listed in settings.NEWS_SOURCES), a run:

1. Works out what we already hold, from the manifests of earlier batches:
   every article in a stored list, every page saved, and how often each page
   that could not be saved has been tried.
2. Asks the source for its list of articles, once per kind of article and
   language. The first time, that is the whole history; after that, only
   articles published since the newest one we hold (less a day, so none is
   missed; duplicates are dropped).
3. Downloads the pages we do not have yet, newest first, one at a time with a
   pause between them. A page is only downloaded if the site's robots.txt
   allows it, and only kept if it is an article from the source's own site.
   A page that is gone, refused or not an article is recorded and tried again
   in later runs, up to settings.NEWS_PAGE_ATTEMPTS times.
   If the site stops answering, the run pauses for a cool-down
   (settings.NEWS_COOL_DOWN_SECONDS) and asks for the same page again; it
   saves what it has and stops only after a few pauses in a row bring no
   answer (settings.NEWS_COOL_DOWNS for the backfill, fewer weekly). It
   also stops when several pages in a row arrive as something other than an
   article, such as a maintenance page.
4. Saves what arrived in batches of up to settings.NEWS_PAGES_PER_BATCH pages.

Where one batch ends up:

    data/raw/source=canada_news/table=news/batch=20261130-150012-001/
        listing-newsreleases-en.json   the list, exactly as the API sent it
                                       (only in a run's first batch, and only
                                       when the list had new articles)
        pages.zip                      the pages, exactly as downloaded
        _manifest.json                 what we downloaded, from where, when,
                                       its terms, and what happened to each page

Like every download, a batch is written to a temporary folder that becomes
the batch folder only once everything is saved (see extract/files.py). So
stopping a run, even with Ctrl-C, loses at most the batch in progress, and the
next run carries on from there. That is what makes the long first download of
the history ("pst backfill-news") safe to stop and start again.

It never opens or changes the downloaded pages, and nothing here is published:
the pages stay in the private bucket. Each source's terms and reuse rule
(settings.CITE_ONLY) are recorded in every manifest.

"pst extract --news" (the weekly download) runs this with the other sources,
fetching only pages of articles published in the last settings.NEWS_RECENT_DAYS
days, up to settings.NEWS_PAGES_PER_RUN pages, with settings.NEWS_WEEKLY_COOL_DOWNS
cool-downs. "pst backfill-news" fetches every page not held yet, with no limit.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import zipfile
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    complete_batches,
    new_build_id,
    raw_batch_folder,
    raw_table_folder,
)
from public_spend_tracker_pipeline.common.settings import (
    CANADA_NEWS_API_READER,
    DATA_ROOT,
    NEWS_COOL_DOWN_SECONDS,
    NEWS_COOL_DOWNS,
    NEWS_LISTING_LIMIT,
    NEWS_LISTING_OVERLAP_DAYS,
    NEWS_NOT_ARTICLES_IN_A_ROW,
    NEWS_PAGE_ATTEMPTS,
    NEWS_PAGE_WAIT_SECONDS,
    NEWS_PAGES_PER_BATCH,
    NEWS_PAGES_PER_RUN,
    NEWS_RECENT_DAYS,
    NEWS_SOURCES,
    NEWS_WEEKLY_COOL_DOWNS,
    USER_AGENT,
    NewsSource,
)
from public_spend_tracker_pipeline.extract.files import (
    ExtractError,
    ExtractResult,
    looks_like_web_page,
    new_release_folder,
    web_page_title,
)

log = logging.getLogger(__name__)

# Every news source stores its downloads under one table name.
NEWS_TABLE = "news"

# The file holding a batch's pages, and where a site's robots rules are.
PAGES_FILE_NAME = "pages.zip"
ROBOTS_PATH = "/robots.txt"

# Batch IDs are the run's ID and the batch's number in the run, e.g.
# "20261130-150012-001", so batches sort in the order they were saved.
BATCH_NUMBER_DIGITS = 3

# Page files are named after a fingerprint of their link (its first characters).
PAGE_NAME_CHARACTERS = 16

# What happened to a page we tried to download.
SAVED = "saved"
GONE = "gone"  # the site says it no longer exists (404 or 410)
REFUSED = "refused"  # robots.txt forbids it, or it is (or moved) off the source's site
NOT_AN_ARTICLE = "not_an_article"  # a web page arrived, but not an article (e.g. maintenance)
FAILED = "failed"  # no answer, or an error from the site, even after retries

# The most redirects followed for one page.
MAX_REDIRECTS = 5

# Answers meaning a page no longer exists.
GONE_STATUS_CODES = frozenset({404, 410})
OK_STATUS_CODE = 200

# Added to the error when a list arrives as a web page instead of data.
WEB_PAGE_HINT = "The site may be down for maintenance: try again later."


class NewsError(ExtractError):
    """A news source answered, but not with what we asked for."""


# --- Articles, lists and pages ------------------------------------------------


@dataclass(frozen=True)
class ListedArticle:
    """One article in a source's list.

    published  When it was published, exactly as the source writes it,
               e.g. "2026-11-25T16:15:02-05:00".
    """

    link: str
    published: str
    type: str
    language: str
    title: str

    @property
    def published_date(self) -> date:
        """The calendar day it was published (in the source's own time zone)."""
        return date.fromisoformat(self.published[:10])


@dataclass(frozen=True)
class Listing:
    """One answer from a source's list of articles, kept exactly as it arrived.

    since  The day the list starts from; None for the whole history.
    """

    type: str
    language: str
    url: str
    since: date | None
    content: bytes
    articles: list[ListedArticle]

    @property
    def file_name(self) -> str:
        """The name it is saved under, e.g. "listing-newsreleases-en.json"."""
        return f"listing-{self.type}-{self.language}.json"


@dataclass(frozen=True)
class PageResult:
    """What happened when we tried to download one article's page.

    status   SAVED, GONE, REFUSED, NOT_AN_ARTICLE or FAILED.
    detail   Why it was not saved, e.g. "404" or "disallowed by robots.txt".
    content  The page, exactly as downloaded; None unless saved.
    """

    article: ListedArticle
    status: str
    detail: str = ""
    final_url: str = ""
    content: bytes | None = None

    @property
    def file_name(self) -> str:
        """The page's name inside pages.zip, from a fingerprint of its link."""
        return page_file_name(self.article.link)

    def record(self) -> dict:
        """The page's entry in the batch manifest."""
        entry = {
            "link": self.article.link,
            "type": self.article.type,
            "language": self.article.language,
            "published": self.article.published,
            "status": self.status,
        }
        if self.detail:
            entry["detail"] = self.detail
        if self.final_url and self.final_url != self.article.link:
            entry["final_url"] = self.final_url
        if self.content is not None:
            entry["file"] = self.file_name
            entry["sha256"] = hashlib.sha256(self.content).hexdigest()
            entry["size_bytes"] = len(self.content)
        return entry


def page_file_name(link: str) -> str:
    """The name a page is saved under, e.g. "3f9a0c2b7d1e4a65.html"."""
    return hashlib.sha256(link.encode()).hexdigest()[:PAGE_NAME_CHARACTERS] + ".html"


# --- Readers: one per way a source lists its articles -------------------------


@dataclass(frozen=True)
class Reader:
    """How to read one kind of article list, and how to recognise an article page.

    listing_request  The address and query for a list of one kind of article
                     in one language, from a given day (None: all of it).
    parse_listing    The articles in a list, as it was downloaded.
    is_article       Whether a downloaded page is an article (and not, say,
                     a maintenance page).
    """

    listing_request: Callable[[NewsSource, str, str, date | None], tuple[str, dict]]
    parse_listing: Callable[[bytes, str, str], list[ListedArticle]]
    is_article: Callable[[bytes], bool]


# Canada.ca's news API. Its answers look like
#   {"feed": {"entry": [{"link": ..., "publishedDate": ..., "title": ..., "teaser": ...}]}}
# It takes one date filter at a time: "publishedDate>=<day>" works, but adding
# an end date as well returns nothing (checked November 2026).
CANADA_NEWS_SINCE_PARAMETER = "publishedDate>"  # sent as publishedDate>=<day>

# Every Canada.ca article page carries its title in this metadata tag.
CANADA_ARTICLE_MARKER = b'name="dcterms.title"'


def canada_news_request(
    source: NewsSource, kind: str, language: str, since: date | None
) -> tuple[str, dict]:
    """The address and query for a list of Canada.ca news, newest first."""
    query = {
        "type": kind,
        "sort": "publishedDate",
        "orderBy": "desc",
        "pick": NEWS_LISTING_LIMIT,
        "format": "json",
    }
    if since is not None:
        query[CANADA_NEWS_SINCE_PARAMETER] = since.isoformat()
    return f"{source.listing_url}/{language}/v2", query


def parse_canada_news(content: bytes, kind: str, language: str) -> list[ListedArticle]:
    """The articles in a Canada.ca news list. Raises NewsError if it is not one."""
    try:
        answer = json.loads(content)
    except json.JSONDecodeError:
        title = web_page_title(content.decode("utf-8", errors="replace"))
        shown = f' ("{title}")' if title else ""
        raise NewsError(
            f"Canada.ca sent a web page{shown} instead of the {language} list of {kind}. "
            f"{WEB_PAGE_HINT}"
        ) from None
    try:
        return [
            ListedArticle(
                link=entry["link"].strip(),
                published=entry["publishedDate"],
                type=kind,
                language=language,
                title=entry["title"].strip(),
            )
            for entry in answer["feed"].get("entry", [])
        ]
    except (KeyError, TypeError, AttributeError) as problem:
        raise NewsError(
            f"Canada.ca's {language} list of {kind} is not in the expected form ({problem!r})"
        ) from None


def is_canada_article(page: bytes) -> bool:
    """Whether a Canada.ca page is an article: a web page with an article title tag."""
    return looks_like_web_page(page) and CANADA_ARTICLE_MARKER in page


READERS: dict[str, Reader] = {
    CANADA_NEWS_API_READER: Reader(canada_news_request, parse_canada_news, is_canada_article),
}


# --- What we already hold -------------------------------------------------------


@dataclass
class Held:
    """What earlier batches hold for one source.

    listed    Every article in a stored list, by link.
    saved     The links whose pages are saved.
    attempts  For each page not saved yet, how many times it has been tried.
    """

    listed: dict[str, ListedArticle] = field(default_factory=dict)
    saved: set[str] = field(default_factory=set)
    attempts: Counter[str] = field(default_factory=Counter)

    def newest(self, kind: str, language: str) -> date | None:
        """The newest publication day held for one kind and language; None if none."""
        days = [
            article.published_date
            for article in self.listed.values()
            if article.type == kind and article.language == language
        ]
        return max(days, default=None)

    def still_wanted(self, article: ListedArticle) -> bool:
        """Whether an article's page should be downloaded: not saved, not given up on."""
        return article.link not in self.saved and self.attempts[article.link] < NEWS_PAGE_ATTEMPTS


def read_held(source: NewsSource, data_root: Path = DATA_ROOT) -> Held:
    """Read every complete batch's manifest and lists to see what we hold."""
    reader = READERS[source.reader]
    held = Held()
    for batch_id in complete_batches(raw_table_folder(source.name, NEWS_TABLE, data_root)):
        folder = raw_batch_folder(source.name, NEWS_TABLE, batch_id, data_root)
        manifest = json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
        for listing in manifest["listings"]:
            content = (folder / listing["file"]).read_bytes()
            for article in reader.parse_listing(content, listing["type"], listing["language"]):
                held.listed.setdefault(article.link, article)
        for page in manifest["pages"]:
            if page["status"] == SAVED:
                held.saved.add(page["link"])
            else:
                held.attempts[page["link"]] += 1
    return held


@dataclass(frozen=True)
class StoredArticle:
    """An article as the stored batches have it, for the steps that read them.

    article     As the newest stored list gives it (lists are fetched again for
                recent days, so a corrected title replaces the old one).
    batch       The ID of the batch whose list last named it.
    page_batch  The folder of the batch holding its saved page; None if no
                page was saved.
    page_file   The page's name inside that batch's pages.zip.
    """

    article: ListedArticle
    batch: str
    page_batch: Path | None
    page_file: str | None


def stored_articles(source: NewsSource, batch_folders: list[Path]) -> list[StoredArticle]:
    """Every article in a source's stored batches, newest first.

    batch_folders are complete batch folders, oldest first.
    """
    reader = READERS[source.reader]
    listed: dict[str, tuple[ListedArticle, str]] = {}
    pages: dict[str, tuple[Path, str]] = {}
    for folder in batch_folders:
        manifest = json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
        for listing in manifest["listings"]:
            content = (folder / listing["file"]).read_bytes()
            for article in reader.parse_listing(content, listing["type"], listing["language"]):
                listed[article.link] = (article, manifest["batch"])
        for page in manifest["pages"]:
            if page["status"] == SAVED:
                pages[page["link"]] = (folder, page["file"])
    stored = [
        StoredArticle(article, batch, *pages.get(link, (None, None)))
        for link, (article, batch) in listed.items()
    ]
    return sorted(
        stored, key=lambda item: (item.article.published, item.article.link), reverse=True
    )


def with_pages(stored: list[StoredArticle]) -> Iterator[tuple[StoredArticle, bytes | None]]:
    """Each article with its saved page (None if there is none), opening each batch once."""
    by_batch: dict[Path, list[StoredArticle]] = {}
    for item in stored:
        if item.page_batch is not None:
            by_batch.setdefault(item.page_batch, []).append(item)
    for folder, items in by_batch.items():
        with zipfile.ZipFile(folder / PAGES_FILE_NAME) as pages_zip:
            for item in items:
                yield item, pages_zip.read(item.page_file)
    yield from ((item, None) for item in stored if item.page_batch is None)


# --- Asking the source ----------------------------------------------------------


def fetch_listing(
    client: httpx.Client, source: NewsSource, kind: str, language: str, since: date | None
) -> Listing:
    """Download a source's list of one kind of article in one language."""
    reader = READERS[source.reader]
    url, query = reader.listing_request(source, kind, language, since)
    response = client.get(url, params=query)
    response.raise_for_status()
    articles = reader.parse_listing(response.content, kind, language)
    if len(articles) >= NEWS_LISTING_LIMIT:
        raise NewsError(
            f"{source.publisher}'s {language} list of {kind} reached {NEWS_LISTING_LIMIT:,} "
            "articles, so it may be cut short. Raise settings.NEWS_LISTING_LIMIT."
        )
    return Listing(kind, language, str(response.url), since, response.content, articles)


def read_robots(client: httpx.Client, source: NewsSource) -> RobotFileParser:
    """The rules in the source site's robots.txt. A site without one allows everything.

    Python's reader matches rules by how paths start and does not understand
    "*" inside a path. No such rule touches news pages on Canada.ca (November 2026).
    """
    response = client.get(f"https://{source.page_host}{ROBOTS_PATH}")
    rules = RobotFileParser()
    if response.status_code in GONE_STATUS_CODES:
        rules.parse([])
    else:
        response.raise_for_status()
        rules.parse(response.text.splitlines())
    return rules


def _on_site(url: str, source: NewsSource) -> bool:
    """Whether an address is a secure page on the source's own site."""
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname == source.page_host


def fetch_page(
    client: httpx.Client, source: NewsSource, rules: RobotFileParser, article: ListedArticle
) -> PageResult:
    """Try to download one article's page. Never raises for a problem with the page.

    Redirects are followed one step at a time, so every address is checked
    (on the source's site, allowed by robots.txt) before anything is asked of it.
    """
    url = article.link
    for _ in range(MAX_REDIRECTS + 1):
        if not _on_site(url, source):
            moved = url != article.link
            detail = f"moved off {source.page_host}" if moved else f"not on {source.page_host}"
            return PageResult(article, REFUSED, detail, url)
        if not rules.can_fetch(USER_AGENT, url):
            return PageResult(article, REFUSED, "disallowed by robots.txt", url)
        try:
            response = client.get(url, follow_redirects=False)
        except httpx.HTTPError as error:
            return PageResult(article, FAILED, type(error).__name__, url)
        if not response.is_redirect:
            break
        url = str(response.url.join(response.headers["Location"]))
    else:
        return PageResult(article, FAILED, f"more than {MAX_REDIRECTS} redirects", url)

    final_url = str(response.url)
    if response.status_code in GONE_STATUS_CODES:
        return PageResult(article, GONE, str(response.status_code), final_url)
    if response.status_code != OK_STATUS_CODE:
        return PageResult(article, FAILED, str(response.status_code), final_url)
    if not READERS[source.reader].is_article(response.content):
        title = web_page_title(response.content.decode("utf-8", errors="replace"))
        return PageResult(article, NOT_AN_ARTICLE, title or "no article title", final_url)
    return PageResult(article, SAVED, final_url=final_url, content=response.content)


# --- Saving batches ---------------------------------------------------------------


@dataclass
class RunTally:
    """What a run has done so far, for the log and the result."""

    batches: int = 0
    saved: int = 0
    not_saved: int = 0
    stopped_because: str = ""


def write_manifest(
    folder: Path,
    source: NewsSource,
    batch_id: str,
    listings: list[Listing],
    pages: list[PageResult],
) -> None:
    """Write the manifest: what we downloaded, from where, when, and its terms."""
    manifest = {
        "source": source.name,
        "publisher": source.publisher,
        "table_name": NEWS_TABLE,
        "purpose": source.purpose,
        "batch": batch_id,
        "reader": source.reader,
        "licence": source.licence,
        "licence_url": source.licence_url,
        "reuse": source.reuse,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "listings": [
            {
                "file": listing.file_name,
                "type": listing.type,
                "language": listing.language,
                "url": listing.url,
                "since": listing.since.isoformat() if listing.since else None,
                "articles": len(listing.articles),
                "sha256": hashlib.sha256(listing.content).hexdigest(),
            }
            for listing in listings
        ],
        "pages_file": PAGES_FILE_NAME if any(page.content for page in pages) else None,
        "pages": [page.record() for page in pages],
    }
    text = json.dumps(manifest, indent=2, ensure_ascii=False)
    (folder / MANIFEST_FILE_NAME).write_text(text + "\n", encoding="utf-8")


def _fetch_with_cool_downs(
    client: httpx.Client,
    source: NewsSource,
    rules: RobotFileParser,
    article: ListedArticle,
    wait: Callable[[float], None],
    cool_downs: int,
) -> PageResult:
    """Download a page, pausing for a cool-down and trying again while the site does not answer.

    Gives up after cool_downs cool-downs in a row, returning the last failure.
    """
    page = fetch_page(client, source, rules, article)
    for cool_down in range(1, cool_downs + 1):
        if page.status != FAILED:
            return page
        log.warning(
            f"{source.page_host} did not answer ({page.detail}): waiting "
            f"{NEWS_COOL_DOWN_SECONDS // 60} minutes before trying again "
            f"(cool-down {cool_down} of {cool_downs})"
        )
        wait(NEWS_COOL_DOWN_SECONDS)
        page = fetch_page(client, source, rules, article)
    return page


def save_batch(
    client: httpx.Client,
    source: NewsSource,
    rules: RobotFileParser,
    batch_id: str,
    listings: list[Listing],
    articles: list[ListedArticle],
    tally: RunTally,
    data_root: Path,
    wait: Callable[[float], None],
    cool_downs: int = NEWS_COOL_DOWNS,
) -> None:
    """Download a batch of pages and save them, with the lists, as one batch folder.

    Stops early, keeping the pages so far, if the site stays silent through
    cool_downs cool-downs or keeps sending pages that are not articles
    (tally.stopped_because then says why).
    """
    batch_folder = raw_batch_folder(source.name, NEWS_TABLE, batch_id, data_root)
    pages: list[PageResult] = []
    not_articles_in_a_row = 0
    with new_release_folder(batch_folder) as folder:
        for listing in listings:
            (folder / listing.file_name).write_bytes(listing.content)
        for article in articles:
            wait(NEWS_PAGE_WAIT_SECONDS)
            page = _fetch_with_cool_downs(client, source, rules, article, wait, cool_downs)
            pages.append(page)
            if page.status == FAILED:
                tally.stopped_because = (
                    f"{source.page_host} did not answer after {cool_downs} cool-downs "
                    f"of {NEWS_COOL_DOWN_SECONDS // 60} minutes (the last: {page.detail})"
                )
                break
            not_articles_in_a_row = (
                not_articles_in_a_row + 1 if page.status == NOT_AN_ARTICLE else 0
            )
            if not_articles_in_a_row >= NEWS_NOT_ARTICLES_IN_A_ROW:
                tally.stopped_because = (
                    f"{not_articles_in_a_row} pages in a row were not articles "
                    f"(the last: {page.detail})"
                )
                break
        saved = [page for page in pages if page.content is not None]
        if saved:
            with zipfile.ZipFile(folder / PAGES_FILE_NAME, "w", zipfile.ZIP_DEFLATED) as pages_zip:
                for page in saved:
                    pages_zip.writestr(page.file_name, page.content)
        write_manifest(folder, source, batch_id, listings, pages)

    tally.batches += 1
    tally.saved += len(saved)
    tally.not_saved += len(pages) - len(saved)


# --- Putting it together --------------------------------------------------------


def extract_source(
    client: httpx.Client,
    source: NewsSource,
    data_root: Path = DATA_ROOT,
    max_pages: int | None = None,
    pages_per_batch: int = NEWS_PAGES_PER_BATCH,
    wait: Callable[[float], None] = time.sleep,
    now: datetime | None = None,
    recent_days: int | None = None,
    cool_downs: int = NEWS_COOL_DOWNS,
) -> ExtractResult:
    """Download a source's new articles and pages, in batches.

    max_pages   The most pages to download in this run; None for no limit.
    recent_days Only download pages of articles published in this many days
                before the run; None for every page not held yet.
    cool_downs  How many cool-downs in a row to wait through before giving up.
    wait        The function that pauses between pages (tests pass one that
                only records the pause).
    now         When the run started, for the batch IDs (tests give it).
    """
    started = now or datetime.now(UTC)
    held = read_held(source, data_root)
    listings = []
    for kind in source.types:
        for language in source.languages:
            newest = held.newest(kind, language)
            since = newest - timedelta(days=NEWS_LISTING_OVERLAP_DAYS) if newest else None
            listings.append(fetch_listing(client, source, kind, language, since))

    new_articles = {
        article.link: article
        for listing in listings
        for article in listing.articles
        if article.link not in held.listed
    }
    every_article = {**held.listed, **new_articles}
    oldest_wanted = None if recent_days is None else started.date() - timedelta(days=recent_days)
    not_held = [article for article in every_article.values() if held.still_wanted(article)]
    wanted = sorted(
        (
            article
            for article in not_held
            if oldest_wanted is None or article.published_date >= oldest_wanted
        ),
        key=lambda article: article.published,
        reverse=True,
    )
    to_download = wanted if max_pages is None else wanted[:max_pages]
    if not new_articles and not to_download:
        return ExtractResult(source.name, "already_current")

    run_id = new_build_id(started)
    rules = read_robots(client, source)
    kept_listings = listings if new_articles else []
    groups = [
        to_download[start : start + pages_per_batch]
        for start in range(0, len(to_download), pages_per_batch)
    ] or [[]]  # new articles but no pages to fetch: save the lists alone
    tally = RunTally()
    for number, group in enumerate(groups, start=1):
        batch_id = f"{run_id}-{number:0{BATCH_NUMBER_DIGITS}d}"
        batch_listings = kept_listings if number == 1 else []
        save_batch(
            client, source, rules, batch_id, batch_listings, group, tally, data_root, wait,
            cool_downs,
        )  # fmt: skip
        log.info(
            f"{source.name}: saved batch {batch_id} "
            f"({tally.saved + tally.not_saved:,} of {len(to_download):,} pages tried)"
        )
        if tally.stopped_because:
            break

    left = len(wanted) - tally.saved - tally.not_saved
    summary = (
        f"{len(new_articles):,} new articles listed; {tally.saved:,} pages saved "
        f"in {tally.batches} batch{'es' if tally.batches != 1 else ''}; "
        f"{tally.not_saved:,} not saved; {left:,} still to download"
    )
    left_to_backfill = len(not_held) - len(wanted)
    if left_to_backfill:
        summary += f" (and {left_to_backfill:,} older pages, left to the backfill)"

    if tally.stopped_because:
        return ExtractResult(
            source.name, "failed", message=f"stopped: {tally.stopped_because}. {summary}"
        )
    return ExtractResult(source.name, "downloaded", datetime.now(UTC).date(), message=summary)


def extract_all(
    client: httpx.Client,
    sources: tuple[NewsSource, ...] = NEWS_SOURCES,
    data_root: Path = DATA_ROOT,
    weekly: bool = False,
    wait: Callable[[float], None] = time.sleep,
) -> list[ExtractResult]:
    """Extract every news source. A failure on one source does not stop the others.

    weekly  The weekly download: only recent articles' pages, a page limit and
            fewer cool-downs (see the settings). Otherwise the backfill: every
            page not held yet.
    """
    results = []
    for source in sources:
        try:
            if weekly:
                result = extract_source(
                    client, source, data_root, wait=wait,
                    max_pages=NEWS_PAGES_PER_RUN,
                    recent_days=NEWS_RECENT_DAYS,
                    cool_downs=NEWS_WEEKLY_COOL_DOWNS,
                )  # fmt: skip
            else:
                result = extract_source(client, source, data_root, wait=wait)
        except (ExtractError, httpx.HTTPError) as error:
            result = ExtractResult(source.name, "failed", message=str(error))
        log.info(result.describe())
        results.append(result)
    return results
