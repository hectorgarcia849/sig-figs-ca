"""Model datasets read straight from the trade document batches (Federal Register, Canada Gazette).

    federal_register_documents  one row per Federal Register document we hold a
                                list entry for: its number, date, type, title,
                                agencies, citation and links, and whether its
                                full text (XML) is saved
    gazette_instruments         one row per regulation or statutory instrument
                                in Canada Gazette Part II (SOR/... and SI/...):
                                its title, enabling act, registration date and issue
    gazette_schedule_items      every tariff item listed in the schedules of a
                                Part II instrument made under the Customs Tariff
                                (surtax orders, remission orders, ...), in order

These sources arrive in batches rather than releases (see
extract/document_batches.py), so, like news, they are read from every batch
by model transformers rather than staged one release at a time. A later batch's
list replaces an earlier one's (lists are fetched again for recent months).
"""

from __future__ import annotations

import html
import json
import re
import zipfile
from collections.abc import Sequence
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

import duckdb

from public_spend_tracker_pipeline.common.paths import MANIFEST_FILE_NAME, MODEL
from public_spend_tracker_pipeline.common.settings import (
    CANADA_GAZETTE_SOURCE,
    FEDERAL_REGISTER_SOURCE,
)
from public_spend_tracker_pipeline.extract.canada_gazette import english_page
from public_spend_tracker_pipeline.extract.document_batches import DOCUMENTS_FILE_NAME, SAVED
from public_spend_tracker_pipeline.transform.base import (
    CheckResult,
    Layout,
    Transformer,
    expect_no_rows,
    has_rows,
    no_duplicate_keys,
    no_missing_values,
    sql_table,
)

ROWS_PER_INSERT = 500
WORK_TABLE_PREFIX = "work_"


def _manifests(batch_folders: Sequence[Path]) -> list[tuple[Path, dict]]:
    """Each batch folder with its manifest, in the order given (oldest first)."""
    return [
        (folder, json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8")))
        for folder in batch_folders
    ]


def _load(db: duckdb.DuckDBPyConnection, table: str, columns: dict[str, str], rows: list) -> None:
    """Put rows from Python into a temporary work table with the given column types."""
    definition = ", ".join(f"{name} {kind}" for name, kind in columns.items())
    db.sql(f"CREATE OR REPLACE TEMP TABLE {table} ({definition})")
    for start in range(0, len(rows), ROWS_PER_INSERT):
        chunk = rows[start : start + ROWS_PER_INSERT]
        db.sql(f"INSERT INTO {table} {sql_table(list(columns), chunk)}")


def _day(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


# --- Federal Register -----------------------------------------------------------

FR_COLUMNS = {
    "document_number": "VARCHAR",
    "publication_date": "DATE",
    "type": "VARCHAR",
    "subtype": "VARCHAR",
    "title": "VARCHAR",
    "agencies": "VARCHAR[]",
    "citation": "VARCHAR",
    "start_page": "INTEGER",
    "end_page": "INTEGER",
    "executive_order_number": "VARCHAR",
    "proclamation_number": "VARCHAR",
    "signing_date": "DATE",
    "effective_on": "DATE",
    "html_url": "VARCHAR",
    "xml_url": "VARCHAR",
    "xml_saved": "BOOLEAN",
    "xml_file": "VARCHAR",
    "listing_batch": "VARCHAR",
    "xml_batch": "VARCHAR",
}


class FederalRegisterDocuments(Transformer):
    """One row per Federal Register document in the stored lists, newest list first."""

    name = "federal_register_documents"
    description = "Federal Register documents (trade agencies and presidential): facts and links"
    stage = MODEL
    reads = (FEDERAL_REGISTER_SOURCE,)
    layout = Layout(
        keys=("document_number",),
        tracked=tuple(
            c for c in FR_COLUMNS if c not in ("document_number", "listing_batch", "xml_batch")
        ),
        ignored=("listing_batch", "xml_batch"),
    )

    def __init__(self, batch_folders: Sequence[Path] = ()) -> None:
        self.batch_folders = batch_folders

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        listed: dict[str, tuple[dict, str]] = {}
        xml: dict[str, tuple[str, str]] = {}
        for folder, manifest in _manifests(self.batch_folders):
            for listing in manifest["listings"]:
                for document in json.loads((folder / listing["file"]).read_text("utf-8")):
                    listed[document["document_number"]] = (document, manifest["batch"])
            for record in manifest["documents"]:
                if record["status"] == SAVED:
                    xml[record["document_number"]] = (manifest["batch"], record["file"])
        rows = []
        for number, (document, batch) in listed.items():
            agencies = tuple(
                a.get("name") or a.get("raw_name") or "" for a in document.get("agencies") or ()
            )
            saved = xml.get(number)
            rows.append(
                (
                    number,
                    _day(document["publication_date"]),
                    document.get("type"),
                    document.get("subtype"),
                    document.get("title") or "(untitled)",
                    agencies,
                    document.get("citation"),
                    document.get("start_page"),
                    document.get("end_page"),
                    _text(document.get("executive_order_number")),
                    _text(document.get("proclamation_number")),
                    _day(document.get("signing_date")),
                    _day(document.get("effective_on")),
                    document.get("html_url"),
                    document.get("full_text_xml_url"),
                    saved is not None,
                    saved[1] if saved else None,
                    batch,
                    saved[0] if saved else None,
                )
            )
        _load(db, WORK_TABLE_PREFIX + self.name, FR_COLUMNS, rows)
        return db.sql(
            f"SELECT * FROM {WORK_TABLE_PREFIX}{self.name} "
            "ORDER BY publication_date, document_number"
        )

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        return [
            has_rows(db, self.name),
            no_duplicate_keys(db, self.name, self.layout.keys),
            no_missing_values(db, self.name, ["publication_date", "type", "title"]),
            expect_no_rows(
                db,
                f"{self.name}: every document with an XML address has its XML saved",
                f"SELECT document_number, publication_date FROM {self.name} "
                "WHERE xml_url IS NOT NULL AND NOT xml_saved",
            ),
        ]


def _text(value) -> str | None:
    return None if value in (None, "") else str(value)


# --- Canada Gazette -----------------------------------------------------------

REGISTRATION = re.compile(r"^(SOR|SI)/\d{4}-\d+$")
DAY_MONTH_YEAR = re.compile(r"^(\d{2})/(\d{2})/(\d{2})$")
EM_DASH = "—"


class _ContentsItems(HTMLParser):
    """The items of a Part II table of contents: for each list item, the pieces
    of text inside its link and after it, split where the page breaks the line."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[tuple[str, list[str], list[str]]] = []
        self._aside = 0
        self._item: tuple[str, list[str], list[str]] | None = None
        self._in_link = False
        self._piece: list[str] = []

    def _end_piece(self) -> None:
        if self._item is not None:
            text = " ".join("".join(self._piece).split())
            if text:
                (self._item[1] if self._in_link else self._item[2]).append(text)
        self._piece = []

    def handle_starttag(self, tag, attrs):
        if tag == "aside":
            self._aside += 1
        elif tag == "li" and not self._aside:
            self._item = ("", [], [])
        elif tag == "a" and self._item is not None and not self._item[0]:
            self._end_piece()
            self._item = (dict(attrs).get("href") or "", self._item[1], self._item[2])
            self._in_link = True
        elif tag == "br":
            self._end_piece()

    def handle_endtag(self, tag):
        if tag == "aside":
            self._aside = max(0, self._aside - 1)
        elif tag == "a" and self._in_link:
            self._end_piece()
            self._in_link = False
        elif tag == "li" and self._item is not None:
            self._end_piece()
            self.items.append(self._item)
            self._item = None

    def handle_data(self, data):
        if self._item is not None:
            self._piece.append(data)


def readable_title(index_title: str) -> str:
    """The index lists titles subject first ("X — Regulations Amending the"); flip them back."""
    if EM_DASH in index_title:
        subject, instrument = index_title.rsplit(EM_DASH, 1)
        return " ".join(f"{instrument} {subject}".split())
    return index_title


def registered_date(match: re.Match | None) -> date | None:
    """A contents page's "dd/mm/yy" registration date; None if absent or impossible
    (the 2023-12-20 issue lists SOR/2023-275 as registered "15/20/23")."""
    if not match:
        return None
    try:
        return date(2000 + int(match[3]), int(match[2]), int(match[1]))
    except ValueError:
        return None


def contents_instruments(contents: bytes, issue_url: str) -> list[dict]:
    """The instruments listed in one Part II issue's table of contents."""
    parser = _ContentsItems()
    parser.feed(contents.decode("utf-8", errors="replace"))
    found = []
    for href, link_pieces, after in parser.items:
        registration = next((piece for piece in after if REGISTRATION.match(piece)), None)
        if not href or not registration or not link_pieces:
            continue
        registered = next((DAY_MONTH_YEAR.match(p) for p in after if DAY_MONTH_YEAR.match(p)), None)
        index_title = " ".join(link_pieces[:-1]) if len(link_pieces) > 1 else link_pieces[0]
        found.append(
            {
                "registration_number": registration,
                "kind": registration.split("/")[0],
                "title": readable_title(index_title),
                "index_title": index_title,
                "act": link_pieces[-1] if len(link_pieces) > 1 else None,
                "registered_on": registered_date(registered),
                "page_url": english_page(urljoin(issue_url, href).split("#")[0]),
            }
        )
    return found


INSTRUMENT_COLUMNS = {
    "registration_number": "VARCHAR",
    "kind": "VARCHAR",
    "title": "VARCHAR",
    "index_title": "VARCHAR",
    "act": "VARCHAR",
    "registered_on": "DATE",
    "issue_date": "DATE",
    "issue": "VARCHAR",
    "page_url": "VARCHAR",
    "page_saved": "BOOLEAN",
    "page_file": "VARCHAR",
    "page_batch": "VARCHAR",
}


def gazette_part_two(
    batch_folders: Sequence[Path],
) -> tuple[list[dict], dict[str, tuple[Path, str]]]:
    """Every Part II instrument in the stored contents, and where each saved page is.

    Returns (instruments, saved pages by address: (batch folder, name in its zip)).
    """
    pages: dict[str, tuple[Path, str]] = {}
    contents: list[tuple[dict, Path]] = []
    for folder, manifest in _manifests(batch_folders):
        for page in manifest["pages"]:
            if page["status"] == SAVED:
                pages[page["url"]] = (folder, page["file"])
        for issue in manifest["issues"]:
            if issue["part"] == 2:
                contents.append((issue, folder))
    instruments = []
    for issue, folder in contents:
        with zipfile.ZipFile(folder / DOCUMENTS_FILE_NAME) as archive:
            page = archive.read(issue["file"])
        for found in contents_instruments(page, issue["url"]):
            instruments.append(
                {**found, "issue_date": date.fromisoformat(issue["date"]), "issue": issue["folder"]}
            )
    return instruments, pages


class GazetteInstruments(Transformer):
    """One row per regulation or statutory instrument published in Canada Gazette Part II."""

    name = "gazette_instruments"
    description = "Canada Gazette Part II regulations and instruments: title, act, dates, page"
    stage = MODEL
    reads = (CANADA_GAZETTE_SOURCE,)
    layout = Layout(
        keys=("registration_number",),
        tracked=tuple(
            c for c in INSTRUMENT_COLUMNS if c not in ("registration_number", "page_batch")
        ),
        ignored=("page_batch",),
    )

    def __init__(self, batch_folders: Sequence[Path] = ()) -> None:
        self.batch_folders = batch_folders

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        instruments, pages = gazette_part_two(self.batch_folders)
        by_number: dict[str, dict] = {}
        for found in instruments:  # an instrument listed twice keeps its first issue
            by_number.setdefault(found["registration_number"], found)
        rows = []
        for found in by_number.values():
            saved = pages.get(found["page_url"])
            rows.append(
                (
                    found["registration_number"],
                    found["kind"],
                    found["title"],
                    found["index_title"],
                    found["act"],
                    found["registered_on"],
                    found["issue_date"],
                    found["issue"],
                    found["page_url"],
                    saved is not None,
                    saved[1] if saved else None,
                    saved[0].name.removeprefix("batch=") if saved else None,
                )
            )
        _load(db, WORK_TABLE_PREFIX + self.name, INSTRUMENT_COLUMNS, rows)
        return db.sql(
            f"SELECT * FROM {WORK_TABLE_PREFIX}{self.name} ORDER BY issue_date, registration_number"
        )

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        return [
            has_rows(db, self.name),
            no_duplicate_keys(db, self.name, self.layout.keys),
            no_missing_values(db, self.name, ["title", "issue_date", "page_url"]),
            expect_no_rows(
                db,
                f"{self.name}: every instrument's page is saved",
                f"SELECT registration_number, page_url FROM {self.name} WHERE NOT page_saved",
            ),
        ]


# A schedule's heading in a Gazette page, e.g. "SCHEDULE 2 (Subsection 1(1) and paragraph 2(a))"
SCHEDULE_HEADING = re.compile(
    r"(SCHEDULE(?: \d+(?:\.\d+)?)? \((?:Section|Sections|Subsection|Paragraph|Paragraphs)"
    r"[^)]*(?:\([^)]*\)[^)]*)*\))"
)
TARIFF_ITEM = re.compile(r"\b\d{4}\.\d{2}\.\d{2}\b")
# Where the order ends and the explanation (not part of the order) begins.
NOT_PART_OF_ORDER = ("REGULATORY IMPACT ANALYSIS", "EXPLANATORY NOTE")
CUSTOMS_TARIFF = "Customs Tariff"
SCHEDULE_COLUMNS = {
    "registration_number": "VARCHAR",
    "schedule_index": "INTEGER",
    "schedule": "VARCHAR",
    "schedule_heading": "VARCHAR",
    "tariff_item": "VARCHAR",
    "position": "INTEGER",
}


def page_text(page: bytes) -> str:
    """A Gazette page's words, without its markup, as one line."""
    text = re.sub(r"<[^>]+>", " ", page.decode("utf-8", errors="replace"))
    return " ".join(html.unescape(text).split())


def order_schedules(page: bytes) -> list[tuple[str, str, list[str]]]:
    """The schedules of an order, in page order: (schedule number or "", heading, tariff items).

    Only the order itself is read: the explanation after it (the Regulatory
    Impact Analysis Statement) is not part of the order and mentions items too.
    """
    text = page_text(page)
    ends = [text.find(marker) for marker in NOT_PART_OF_ORDER if marker in text]
    text = text[: min(ends)] if ends else text
    parts = SCHEDULE_HEADING.split(text)
    schedules = []
    for i in range(1, len(parts), 2):
        number = re.match(r"SCHEDULE ?(\d+(?:\.\d+)?)?", parts[i]).group(1) or ""
        heading = " ".join(parts[i + 1].split()[:12])
        schedules.append((number, f"{parts[i]} {heading}"[:200], TARIFF_ITEM.findall(parts[i + 1])))
    return schedules


class GazetteScheduleItems(Transformer):
    """Every tariff item in the schedules of Part II instruments made under the Customs Tariff."""

    name = "gazette_schedule_items"
    description = "Tariff items listed in the schedules of Customs Tariff orders (Gazette Part II)"
    stage = MODEL
    reads = (CANADA_GAZETTE_SOURCE,)
    layout = Layout(
        keys=("registration_number", "schedule_index", "tariff_item"),
        tracked=("schedule", "schedule_heading", "position"),
    )

    def __init__(self, batch_folders: Sequence[Path] = ()) -> None:
        self.batch_folders = batch_folders

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        instruments, pages = gazette_part_two(self.batch_folders)
        rows = []
        done: set[str] = set()
        for found in instruments:
            number = found["registration_number"]
            act = found["act"] or ""
            if number in done or CUSTOMS_TARIFF not in act or found["page_url"] not in pages:
                continue
            done.add(number)
            folder, file = pages[found["page_url"]]
            with zipfile.ZipFile(folder / DOCUMENTS_FILE_NAME) as archive:
                page = archive.read(file)
            for index, (schedule, heading, items) in enumerate(order_schedules(page), start=1):
                seen: set[str] = set()
                for item in items:
                    if item not in seen:
                        seen.add(item)
                        rows.append((number, index, schedule, heading, item, len(seen)))
        _load(db, WORK_TABLE_PREFIX + self.name, SCHEDULE_COLUMNS, rows)
        return db.sql(
            f"SELECT * FROM {WORK_TABLE_PREFIX}{self.name} "
            "ORDER BY registration_number, schedule_index, position"
        )

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        return [no_duplicate_keys(db, self.name, self.layout.keys)]
