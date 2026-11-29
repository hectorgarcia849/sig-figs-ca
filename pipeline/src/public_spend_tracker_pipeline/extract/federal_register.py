"""Download Federal Register documents (US trade agencies and presidential documents) for research.

Run it from the repository root with:

    uv run pst research-extract --only federal_register

The Federal Register is the US government's official daily publication of
rules, notices and presidential documents. We keep every document from the
trade agencies in settings.FEDERAL_REGISTER_TRADE_AGENCIES plus every
presidential document (most tariff actions are proclamations), from
settings.TRADE_DOCUMENTS_START to today: about 2,000 documents a year.

For each calendar month a run:

1. Asks the free public API for the month's list (two searches: presidential
   documents, and the trade agencies' documents), unless the list is already
   stored and the month is more than settings.FEDERAL_REGISTER_RELIST_DAYS old.
2. Downloads the full text (XML, the official text) of every listed document
   we do not hold yet, one at a time with a short pause between them.
3. Saves the list and the documents as one batch (extract/document_batches.py).

A document that cannot be saved is recorded in its batch's manifest and tried
again in later runs, up to settings.TRADE_DOCUMENT_ATTEMPTS times. The first
run takes a couple of hours; it is safe to stop and run again.

    data/research/raw/source=federal_register/table=documents/batch=20261129-031500-001/
        listing-2018-01.json   the month's list, as the API described each document
        documents.zip          2018-01-02_2017-28324.xml ...  (publication date, document number)
        _manifest.json
"""

from __future__ import annotations

import json
import logging
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from public_spend_tracker_pipeline.common.paths import new_build_id
from public_spend_tracker_pipeline.common.settings import (
    FEDERAL_REGISTER_API_URL,
    FEDERAL_REGISTER_FIELDS,
    FEDERAL_REGISTER_HOME,
    FEDERAL_REGISTER_PAGE_SIZE,
    FEDERAL_REGISTER_RELIST_DAYS,
    FEDERAL_REGISTER_SOURCE,
    FEDERAL_REGISTER_TABLE,
    FEDERAL_REGISTER_TRADE_AGENCIES,
    FEDERAL_REGISTER_WAIT_SECONDS,
    TRADE_DOCUMENT_ATTEMPTS,
    TRADE_DOCUMENTS_START,
    US_PUBLIC_DOMAIN,
    US_PUBLIC_DOMAIN_URL,
)
from public_spend_tracker_pipeline.extract.document_batches import (
    FAILED,
    SAVED,
    Saved,
    batch_ids,
    now_utc,
    save_batch,
    stored_manifests,
)
from public_spend_tracker_pipeline.extract.files import (
    ExtractError,
    ExtractResult,
    looks_like_web_page,
)

log = logging.getLogger(__name__)

LABEL = f"{FEDERAL_REGISTER_SOURCE} {FEDERAL_REGISTER_TABLE}"

# After this many documents in a row cannot be downloaded, the site is taken to
# be down: the run saves what it has and stops (the rest is tried next run).
FAILURES_IN_A_ROW_TO_STOP = 10

# The two searches run for every month: presidential documents, and everything
# from the trade agencies.
SEARCHES: tuple[tuple[str, list[tuple[str, str]]], ...] = (
    ("presidential documents", [("conditions[type][]", "PRESDOCU")]),
    (
        "trade agencies",
        [("conditions[agencies][]", agency) for agency in FEDERAL_REGISTER_TRADE_AGENCIES],
    ),
)


class FederalRegisterError(ExtractError):
    """The Federal Register answered, but not with what we asked for."""


@dataclass
class Held:
    """What earlier batches hold.

    listings  Each month's newest stored list: {"2018-01": [document, ...]}.
    listing_sha256  The fingerprint of each month's newest stored list.
    saved     The document numbers whose full text is saved.
    attempts  For each document not saved yet, how many times it has been tried.
    """

    listings: dict[str, list[dict]] = field(default_factory=dict)
    listing_sha256: dict[str, str] = field(default_factory=dict)
    saved: set[str] = field(default_factory=set)
    attempts: Counter[str] = field(default_factory=Counter)

    def wanted(self, document: dict) -> bool:
        """Whether a listed document's full text should be downloaded."""
        number = document["document_number"]
        return (
            bool(document.get("full_text_xml_url"))
            and number not in self.saved
            and self.attempts[number] < TRADE_DOCUMENT_ATTEMPTS
        )


def read_held(data_root: Path) -> Held:
    """Read every complete batch's manifest and lists to see what we hold."""
    held = Held()
    for _, folder, manifest in stored_manifests(
        FEDERAL_REGISTER_SOURCE, FEDERAL_REGISTER_TABLE, data_root
    ):
        for listing in manifest["listings"]:
            held.listings[listing["month"]] = json.loads(
                (folder / listing["file"]).read_text("utf-8")
            )
            held.listing_sha256[listing["month"]] = listing["sha256"]
        for document in manifest["documents"]:
            if document["status"] == SAVED:
                held.saved.add(document["document_number"])
            else:
                held.attempts[document["document_number"]] += 1
    return held


def months(first_day: date, last_day: date) -> list[tuple[date, date]]:
    """Calendar months from first_day to last_day: [(first day, last day), ...]."""
    found = []
    start = first_day.replace(day=1)
    while start <= last_day:
        next_month = (start + timedelta(days=32)).replace(day=1)
        found.append((max(start, first_day), min(next_month - timedelta(days=1), last_day)))
        start = next_month
    return found


def search(
    client: httpx.Client, first: date, last: date, conditions: list[tuple[str, str]]
) -> list[dict]:
    """Every document one search finds between two days, following the API's pages."""
    params: list[tuple[str, str]] | None = [
        ("per_page", str(FEDERAL_REGISTER_PAGE_SIZE)),
        ("order", "oldest"),
        ("conditions[publication_date][gte]", first.isoformat()),
        ("conditions[publication_date][lte]", last.isoformat()),
        *[("fields[]", name) for name in FEDERAL_REGISTER_FIELDS],
        *conditions,
    ]
    url: str | None = FEDERAL_REGISTER_API_URL
    found: list[dict] = []
    while url:
        response = client.get(url, params=params)
        response.raise_for_status()
        data = response.json()
        if data.get("count", 0) > data.get("total_pages", 1) * FEDERAL_REGISTER_PAGE_SIZE:
            raise FederalRegisterError(
                f"{first} to {last}: {data['count']} results, more than the API can page through"
            )
        found += data.get("results") or []
        url, params = data.get("next_page_url"), None  # the next page's address carries the query
    return found


def list_month(client: httpx.Client, first: date, last: date) -> Saved:
    """One month's list: every document either search finds, once each, oldest first."""
    by_number: dict[str, dict] = {}
    for _, conditions in SEARCHES:
        for document in search(client, first, last, conditions):
            by_number.setdefault(document["document_number"], document)
    documents = sorted(
        by_number.values(), key=lambda d: (d["publication_date"], d["document_number"])
    )
    content = json.dumps(documents, indent=1, ensure_ascii=False).encode("utf-8")
    return Saved(f"listing-{first:%Y-%m}.json", content)


def document_file_name(document: dict) -> str:
    """The name a document's XML is saved under, e.g. "2026-07-23_2026-14997.xml"."""
    return f"{document['publication_date']}_{document['document_number']}.xml"


def fetch_document(client: httpx.Client, document: dict) -> tuple[Saved | None, dict]:
    """Download one document's XML. Never raises: a problem is reported in the record."""
    url = document["full_text_xml_url"]
    record = {
        "document_number": document["document_number"],
        "publication_date": document["publication_date"],
        "type": document.get("type"),
        "url": url,
    }
    try:
        response = client.get(url)
        response.raise_for_status()
    except httpx.HTTPError as error:
        return None, {**record, "status": FAILED, "detail": f"{type(error).__name__}: {error}"}
    content = response.content
    if looks_like_web_page(content[:512]) or not content.lstrip().startswith(b"<"):
        return None, {**record, "status": FAILED, "detail": "not XML"}
    saved = Saved(document_file_name(document), content)
    return saved, {
        **record,
        "status": SAVED,
        "file": saved.name,
        "sha256": saved.sha256,
        "size_bytes": len(content),
    }


def _manifest(listings: list[tuple[str, Saved, str]], records: list[dict]) -> dict:
    """A batch's manifest, apart from the batch ID (added when saved)."""
    return {
        "source": FEDERAL_REGISTER_SOURCE,
        "publisher": "Office of the Federal Register (US National Archives)",
        "table_name": FEDERAL_REGISTER_TABLE,
        "purpose": "US trade agencies' documents and presidential documents, for tariff research",
        "listing_url": FEDERAL_REGISTER_HOME,
        "licence": US_PUBLIC_DOMAIN,
        "licence_url": US_PUBLIC_DOMAIN_URL,
        "fetched_at": now_utc(),
        "listings": [
            {
                "month": month,
                "file": saved.name,
                "url": url,
                "documents": len(json.loads(saved.content)),
                "sha256": saved.sha256,
            }
            for month, saved, url in listings
        ],
        "documents": records,
    }


def extract_federal_register(
    client: httpx.Client,
    data_root: Path,
    today: date | None = None,
    run_id: str | None = None,
    wait: Callable[[float], None] = time.sleep,
) -> ExtractResult:
    """Download every month's list and every document not held yet. root is the research folder."""
    today = today or datetime.now(UTC).date()
    held = read_held(data_root)
    ids = batch_ids(run_id or new_build_id())
    saved_total = failed_total = batches = 0
    failures_in_a_row = 0
    for first, last in months(TRADE_DOCUMENTS_START, today):
        month = f"{first:%Y-%m}"
        lists: list[tuple[str, Saved, str]] = []
        if month not in held.listings or (today - last).days < FEDERAL_REGISTER_RELIST_DAYS:
            listing = list_month(client, first, last)
            documents = json.loads(listing.content)
            if held.listing_sha256.get(month) != listing.sha256:
                lists.append((month, listing, f"{FEDERAL_REGISTER_API_URL} ({first} to {last})"))
        else:
            documents = held.listings[month]
        wanted = [document for document in documents if held.wanted(document)]
        if not lists and not wanted:
            continue

        saved_documents: list[Saved] = []
        records: list[dict] = []
        for document in wanted:
            wait(FEDERAL_REGISTER_WAIT_SECONDS)
            saved, record = fetch_document(client, document)
            records.append(record)
            if saved:
                saved_documents.append(saved)
                failures_in_a_row = 0
            else:
                failures_in_a_row += 1
                log.warning(f"Federal Register {record['document_number']}: {record['detail']}")
                if failures_in_a_row >= FAILURES_IN_A_ROW_TO_STOP:
                    break
        save_batch(
            FEDERAL_REGISTER_SOURCE,
            FEDERAL_REGISTER_TABLE,
            next(ids),
            data_root,
            [saved for _, saved, _ in lists],
            saved_documents,
            _manifest(lists, records),
        )
        batches += 1
        saved_total += len(saved_documents)
        failed_total += len(records) - len(saved_documents)
        log.info(
            f"Federal Register {month}: {len(documents)} listed, {len(saved_documents)} saved"
            + (
                f", {len(records) - len(saved_documents)} not saved"
                if len(records) > len(saved_documents)
                else ""
            )
        )
        if failures_in_a_row >= FAILURES_IN_A_ROW_TO_STOP:
            return ExtractResult(
                LABEL,
                "failed",
                today,
                f"stopped: {FAILURES_IN_A_ROW_TO_STOP} documents "
                f"in a row could not be downloaded; {saved_total} saved this run",
            )
    if not batches:
        return ExtractResult(LABEL, "already_current", today, "nothing new")
    return ExtractResult(
        LABEL,
        "downloaded",
        today,
        f"{saved_total} documents saved in {batches} batches, {failed_total} not saved",
    )
