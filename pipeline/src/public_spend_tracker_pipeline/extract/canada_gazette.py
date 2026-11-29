"""Download every Canada Gazette issue (Parts I and II) for research.

Run it from the repository root with:

    uv run pst research-extract --only canada_gazette

The Canada Gazette is the Government of Canada's official publication:

    Part I   (weekly) notices, orders in council and proposed regulations
    Part II  (every second Wednesday) regulations and statutory instruments as
             made, each with its registration number (SOR/... or SI/...)

It has no API, so a run reads its web pages, English only:

1. Each part's yearly index page, which lists that year's issues (asked for
   again for the current year, and for last year during January).
2. Each issue's table of contents, once: issues never change.
3. Every page the table of contents links to inside the issue (Part II: one
   page per regulation; Part I: a few pages of notices). Links to the same
   page with different anchors are one page.

Everything is kept, not just trade, so a new research topic needs no new
download. One batch per part and month of issues (extract/document_batches.py):

    data/research/raw/source=canada_gazette/table=issues/batch=20261129-031500-001/
        index-p2-2018.html     the yearly index, when it was fetched in this batch
        documents.zip          p2/2018-07-11/index-eng.html, p2/2018-07-11/sor-dors152-eng.html ...
        _manifest.json

A page that cannot be saved is recorded and tried again in later runs, up to
settings.TRADE_DOCUMENT_ATTEMPTS times. The first run takes a few hours; it is
safe to stop and run again.
"""

from __future__ import annotations

import logging
import re
import time
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

import httpx

from public_spend_tracker_pipeline.common.paths import new_build_id
from public_spend_tracker_pipeline.common.settings import (
    CANADA_CA_TERMS,
    CANADA_CA_TERMS_URL,
    CANADA_GAZETTE_HOME,
    CANADA_GAZETTE_PARTS,
    CANADA_GAZETTE_SOURCE,
    CANADA_GAZETTE_TABLE,
    CANADA_GAZETTE_WAIT_SECONDS,
    CANADA_GAZETTE_YEAR_INDEX,
    TRADE_DOCUMENT_ATTEMPTS,
    TRADE_DOCUMENTS_START,
)
from public_spend_tracker_pipeline.extract.document_batches import (
    DOCUMENTS_FILE_NAME,
    FAILED,
    SAVED,
    Saved,
    batch_ids,
    now_utc,
    save_batch,
    stored_manifests,
)
from public_spend_tracker_pipeline.extract.files import ExtractError, ExtractResult

log = logging.getLogger(__name__)

LABEL = f"{CANADA_GAZETTE_SOURCE} {CANADA_GAZETTE_TABLE}"

# The address of one issue's table of contents, e.g.
# https://gazette.gc.ca/rp-pr/p2/2026/2026-10-21/html/index-eng.html. Extra
# issues have a suffix after the date (e.g. 2026-10-21-x1).
ISSUE_URL = re.compile(
    r"^https://gazette\.gc\.ca/rp-pr/p(?P<part>[12])/(?P<year>\d{4})/"
    r"(?P<folder>(?P<date>\d{4}-\d{2}-\d{2})[^/]*)/html/index-eng\.html$"
)
CONTENTS_PAGE = "index-eng.html"
ENGLISH_PAGE_ENDING = "-eng.html"
FRENCH_PAGE_ENDING = "-fra.html"

# After this many pages in a row cannot be downloaded, the site is taken to be
# down: the run saves what it has and stops (the rest is tried next run).
FAILURES_IN_A_ROW_TO_STOP = 10


class CanadaGazetteError(ExtractError):
    """The Gazette answered, but not with what we asked for."""


class _Links(HTMLParser):
    """Collects the href of every link on a page."""

    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.hrefs.append(href)


def links(page: bytes, page_url: str) -> list[str]:
    """Every link on a page, as a full address without its #anchor."""
    parser = _Links()
    parser.feed(page.decode("utf-8", errors="replace"))
    return [urljoin(page_url, href).split("#")[0] for href in parser.hrefs]


@dataclass(frozen=True)
class Issue:
    """One issue: its part, date, folder name (date plus any suffix) and contents address."""

    part: int
    day: date
    folder: str
    url: str

    @property
    def prefix(self) -> str:
        """The start of every page address inside the issue."""
        return self.url.rsplit("/", 1)[0] + "/"

    def zip_name(self, page_url: str) -> str:
        """A page's name in documents.zip, e.g. "p2/2018-07-11/sor-dors152-eng.html"."""
        return f"p{self.part}/{self.folder}/{page_url.removeprefix(self.prefix)}"


def issues_in_index(page: bytes, index_url: str) -> list[Issue]:
    """Every issue a yearly index page lists, oldest first."""
    found = set()
    for url in links(page, index_url):
        match = ISSUE_URL.match(url)
        if match:
            day = date.fromisoformat(match["date"])
            found.add(Issue(int(match["part"]), day, match["folder"], url))
    return sorted(found, key=lambda issue: (issue.day, issue.folder))


def english_page(url: str) -> str:
    """A page's English address. Some English contents pages link to the French
    versions (the 2026-06-03 Part II issue links all its instruments so)."""
    if url.endswith(FRENCH_PAGE_ENDING):
        return url.removesuffix(FRENCH_PAGE_ENDING) + ENGLISH_PAGE_ENDING
    return url


def issue_pages(contents: bytes, issue: Issue) -> list[str]:
    """Every English page an issue's table of contents links to inside the issue."""
    pages = {
        english_page(url)
        for url in links(contents, issue.url)
        if url.startswith(issue.prefix) and url.endswith((ENGLISH_PAGE_ENDING, FRENCH_PAGE_ENDING))
    }
    return sorted(pages - {issue.url})


@dataclass
class Held:
    """What earlier batches hold.

    indexes      Each part and year's newest stored index: {(2, 2018): (sha256, file path)}.
    contents     The issues whose table of contents is saved, and where it is saved
                 (the batch folder and its name in documents.zip), so the pages it
                 lists are read from it again each run.
    saved        The page addresses saved.
    attempts     For each page not saved yet, how many times it has been tried.
    """

    indexes: dict[tuple[int, int], tuple[str, Path]] = field(default_factory=dict)
    contents: dict[str, tuple[Path, str]] = field(default_factory=dict)
    saved: set[str] = field(default_factory=set)
    attempts: Counter[str] = field(default_factory=Counter)

    def wanted(self, page_url: str) -> bool:
        """Whether a page should be downloaded: not saved, not given up on."""
        return page_url not in self.saved and self.attempts[page_url] < TRADE_DOCUMENT_ATTEMPTS


def read_held(data_root: Path) -> Held:
    """Read every complete batch's manifest to see what we hold."""
    held = Held()
    for _, folder, manifest in stored_manifests(
        CANADA_GAZETTE_SOURCE, CANADA_GAZETTE_TABLE, data_root
    ):
        for index in manifest["indexes"]:
            held.indexes[(index["part"], index["year"])] = (index["sha256"], folder / index["file"])
        for issue in manifest["issues"]:
            held.contents[issue["url"]] = (folder, issue["file"])
        for page in manifest["pages"]:
            if page["status"] == SAVED:
                held.saved.add(page["url"])
            else:
                held.attempts[page["url"]] += 1
    return held


def _get(client: httpx.Client, url: str) -> bytes:
    """Download one Gazette page; raise CanadaGazetteError if it is not a web page."""
    response = client.get(url)
    response.raise_for_status()
    if b"<html" not in response.content[:2000].lower():
        raise CanadaGazetteError(f"{url} did not return a web page")
    return response.content


def _years_to_relist(today: date) -> set[int]:
    """The years whose index is fetched again: this year, and last year during January."""
    return {today.year, today.year - 1} if today.month == 1 else {today.year}


def _manifest(indexes: list[dict], issues: list[dict], pages: list[dict]) -> dict:
    """A batch's manifest, apart from the batch ID (added when saved)."""
    return {
        "source": CANADA_GAZETTE_SOURCE,
        "publisher": "Canada Gazette, Public Services and Procurement Canada",
        "table_name": CANADA_GAZETTE_TABLE,
        "purpose": "Every notice, regulation and order in Parts I and II, for tariff research",
        "listing_url": CANADA_GAZETTE_HOME,
        "licence": CANADA_CA_TERMS,
        "licence_url": CANADA_CA_TERMS_URL,
        "fetched_at": now_utc(),
        "indexes": indexes,
        "issues": issues,
        "pages": pages,
    }


def extract_canada_gazette(
    client: httpx.Client,
    data_root: Path,
    today: date | None = None,
    run_id: str | None = None,
    wait: Callable[[float], None] = time.sleep,
) -> ExtractResult:
    """Download every issue's contents and pages not held yet. data_root is the research folder."""
    today = today or datetime.now(UTC).date()
    held = read_held(data_root)
    ids = batch_ids(run_id or new_build_id())
    saved_total = failed_total = batches = 0
    failures_in_a_row = 0

    def fetch(url: str) -> bytes:
        wait(CANADA_GAZETTE_WAIT_SECONDS)
        return _get(client, url)

    for part in CANADA_GAZETTE_PARTS:
        for year in range(TRADE_DOCUMENTS_START.year, today.year + 1):
            index_url = CANADA_GAZETTE_YEAR_INDEX.format(part=part, year=year)
            new_index: Saved | None = None
            stored = held.indexes.get((part, year))
            if stored and year not in _years_to_relist(today):
                index_page = stored[1].read_bytes()
            else:
                index_page = fetch(index_url)
                new_index = Saved(f"index-p{part}-{year}.html", index_page)
                if stored and stored[0] == new_index.sha256:
                    new_index = None  # unchanged since we last stored it
            by_month: dict[str, list[Issue]] = defaultdict(list)
            for issue in issues_in_index(index_page, index_url):
                if TRADE_DOCUMENTS_START <= issue.day <= today:
                    by_month[f"{issue.day:%Y-%m}"].append(issue)
            if not by_month and new_index:
                by_month[f"{year}-01"] = []  # still store the new index

            for month, issues in sorted(by_month.items()):
                documents: list[Saved] = []
                issue_records: list[dict] = []
                page_records: list[dict] = []
                stopped = False
                for issue in issues:
                    if issue.url in held.contents:
                        folder, file = held.contents[issue.url]
                        with zipfile.ZipFile(folder / DOCUMENTS_FILE_NAME) as zipped:
                            pages = issue_pages(zipped.read(file), issue)
                    else:
                        try:
                            contents = fetch(issue.url)
                        except (httpx.HTTPError, CanadaGazetteError) as error:
                            log.warning(f"Gazette {issue.url}: {error}")
                            failures_in_a_row += 1
                            stopped = failures_in_a_row >= FAILURES_IN_A_ROW_TO_STOP
                            if stopped:
                                break
                            continue
                        failures_in_a_row = 0
                        pages = issue_pages(contents, issue)
                        saved = Saved(issue.zip_name(issue.url), contents)
                        documents.append(saved)
                        issue_records.append(
                            {
                                "part": part,
                                "date": issue.day.isoformat(),
                                "folder": issue.folder,
                                "url": issue.url,
                                "file": saved.name,
                                "sha256": saved.sha256,
                                "pages": pages,
                            }
                        )
                    for page_url in pages:
                        if not held.wanted(page_url):
                            continue
                        record = {"part": part, "issue": issue.folder, "url": page_url}
                        try:
                            content = fetch(page_url)
                        except (httpx.HTTPError, CanadaGazetteError) as error:
                            page_records.append(
                                {
                                    **record,
                                    "status": FAILED,
                                    "detail": f"{type(error).__name__}: {error}",
                                }
                            )
                            log.warning(f"Gazette {page_url}: {error}")
                            failures_in_a_row += 1
                            stopped = failures_in_a_row >= FAILURES_IN_A_ROW_TO_STOP
                            if stopped:
                                break
                            continue
                        failures_in_a_row = 0
                        saved = Saved(issue.zip_name(page_url), content)
                        documents.append(saved)
                        page_records.append(
                            {
                                **record,
                                "status": SAVED,
                                "file": saved.name,
                                "sha256": saved.sha256,
                                "size_bytes": len(content),
                            }
                        )
                    if stopped:
                        break

                index_records = []
                lists = []
                if new_index:
                    lists.append(new_index)
                    index_records.append(
                        {
                            "part": part,
                            "year": year,
                            "url": index_url,
                            "file": new_index.name,
                            "sha256": new_index.sha256,
                        }
                    )
                    new_index = None  # stored once, with the first batch of the year
                if not (lists or documents or page_records):
                    continue
                save_batch(
                    CANADA_GAZETTE_SOURCE,
                    CANADA_GAZETTE_TABLE,
                    next(ids),
                    data_root,
                    lists,
                    documents,
                    _manifest(index_records, issue_records, page_records),
                )
                batches += 1
                pages_saved = sum(1 for record in page_records if record["status"] == SAVED)
                saved_total += pages_saved
                failed_total += len(page_records) - pages_saved
                log.info(
                    f"Gazette Part {'I' if part == 1 else 'II'} {month}: {len(issue_records)} new "
                    f"issues, {pages_saved} pages saved"
                    + (
                        f", {len(page_records) - pages_saved} not saved"
                        if len(page_records) > pages_saved
                        else ""
                    )
                )
                if stopped:
                    return ExtractResult(
                        LABEL,
                        "failed",
                        today,
                        f"stopped: {FAILURES_IN_A_ROW_TO_STOP} pages in a row could not "
                        f"be downloaded; {saved_total} saved this run",
                    )
    if not batches:
        return ExtractResult(LABEL, "already_current", today, "nothing new")
    return ExtractResult(
        LABEL,
        "downloaded",
        today,
        f"{saved_total} pages saved in {batches} batches, {failed_total} not saved",
    )
