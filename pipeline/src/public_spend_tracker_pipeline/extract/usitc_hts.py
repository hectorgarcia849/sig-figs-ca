"""Download Chapter 99 of every US tariff schedule (HTSUS) release, for research.

Run it from the repository root with:

    uv run pst research-extract --only usitc_hts

The US International Trade Commission (USITC) publishes the Harmonized Tariff
Schedule of the United States as a series of releases (a basic edition each
year, then revisions as duties change). Chapter 99 holds the temporary
duties: Section 232, 201, 301, 338, IEEPA and so on, with the lists of
products each one covers. It is published only as a PDF (no XML), so the PDF
is kept exactly as published; turning it into text is a transformer's job.

A run:

1. Stores USITC's list of releases as a published file (extract/published.py),
   so the names and dates of every release are kept.
2. Downloads Chapter 99 of every release that took effect on or after
   settings.TRADE_DOCUMENTS_START (or was still in effect then) and is not
   stored yet. Releases never change once published.

Each release is stored under the date it took effect:

    data/research/raw/source=usitc_hts/table=chapter_99/release=2026-11-10/
        chapter_99.pdf
        _manifest.json    with the release's USITC name (e.g. "2026HTSRev23") and dates

About 180 releases since 2018, 5 to 15 MB each (about 2.3 GB in all).
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    complete_releases,
    raw_release_folder,
    raw_table_folder,
)
from public_spend_tracker_pipeline.common.settings import (
    PDF_SIGNATURE,
    TRADE_DOCUMENTS_START,
    US_PUBLIC_DOMAIN,
    US_PUBLIC_DOMAIN_URL,
    USITC_HTS_FILE_URL,
    USITC_HTS_HOME,
    USITC_HTS_RELEASE_LIST,
    USITC_HTS_SOURCE,
    USITC_HTS_TABLE,
)
from public_spend_tracker_pipeline.extract import published
from public_spend_tracker_pipeline.extract.files import (
    ExtractError,
    ExtractResult,
    new_release_folder,
    save_download,
    web_page_title,
)

log = logging.getLogger(__name__)

LABEL = f"{USITC_HTS_SOURCE} {USITC_HTS_TABLE}"
PDF_FILE_NAME = "chapter_99.pdf"
USITC_DATE_FORMAT = "%m/%d/%Y"  # how the release list writes dates, e.g. "11/10/2026"


class UsitcHtsError(ExtractError):
    """USITC answered, but not with what we asked for."""


def _usitc_date(text: str | None) -> date | None:
    """A date as the release list writes it ("11/10/2026"); None if missing or unreadable."""
    try:
        return datetime.strptime(text or "", USITC_DATE_FORMAT).date()
    except ValueError:
        return None


def releases_wanted(release_list: bytes, first_day: date, today: date) -> list[dict]:
    """The releases in effect at any time from first_day to today, oldest first.

    Each is a dict with name, start and end (end None for the current release).
    Entries that are not HTS editions (old odd names like "NTE") are skipped.
    """
    wanted = []
    for entry in json.loads(release_list):
        start = _usitc_date(entry.get("releaseStartDate"))
        end = _usitc_date(entry.get("releaseEndDate"))
        if not entry.get("name", "")[:4].isdigit() or start is None:
            continue
        if start <= today and (end is None or end >= first_day):
            wanted.append(
                {
                    "name": entry["name"],
                    "start": start,
                    "end": end,
                    "description": entry.get("description"),
                }
            )
    wanted.sort(key=lambda release: release["start"])
    return wanted


def _check_pdf(start: bytes) -> None:
    """Refuse a download that is not a PDF (USITC answers unknown releases with a web page)."""
    if not start.startswith(PDF_SIGNATURE):
        title = web_page_title(start.decode("utf-8", errors="replace"))
        raise UsitcHtsError(
            f"USITC sent something else{f' ({title!r})' if title else ''} instead of a PDF"
        )


def extract_release(client: httpx.Client, release: dict, data_root: Path) -> ExtractResult:
    """Download one release's Chapter 99 into its release folder."""
    label = f"{LABEL} {release['name']}"
    folder = raw_release_folder(USITC_HTS_SOURCE, USITC_HTS_TABLE, release["start"], data_root)
    url = USITC_HTS_FILE_URL.format(release=release["name"])
    with new_release_folder(folder) as temp:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            downloaded = save_download(response, temp / PDF_FILE_NAME, "en", _check_pdf)
        manifest = {
            "source": USITC_HTS_SOURCE,
            "publisher": "US International Trade Commission",
            "table_name": USITC_HTS_TABLE,
            "purpose": "The US tariff schedule's temporary duties and the products they cover",
            "release": release["start"].isoformat(),
            "hts_release": release["name"],
            "hts_release_description": release["description"],
            "hts_release_start": release["start"].isoformat(),
            "hts_release_end": release["end"].isoformat() if release["end"] else None,
            "listing_url": USITC_HTS_HOME,
            "licence": US_PUBLIC_DOMAIN,
            "licence_url": US_PUBLIC_DOMAIN_URL,
            "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "files": [asdict(downloaded)],
        }
        text = json.dumps(manifest, indent=2, ensure_ascii=False)
        (temp / MANIFEST_FILE_NAME).write_text(text + "\n", encoding="utf-8")
    return ExtractResult(label, "downloaded", release["start"])


def extract_usitc_hts(
    client: httpx.Client, data_root: Path, today: date | None = None
) -> list[ExtractResult]:
    """Store the release list, then every wanted release not stored yet. One result per download."""
    today = today or datetime.now(UTC).date()
    results = [published.extract_file(client, USITC_HTS_RELEASE_LIST, data_root, today)]
    log.info(results[0].describe())
    newest = published.newest_release(USITC_HTS_RELEASE_LIST, data_root)
    if newest is None:
        raise UsitcHtsError("the list of releases could not be stored")
    list_folder = raw_release_folder(
        USITC_HTS_SOURCE, USITC_HTS_RELEASE_LIST.name, newest[0], data_root
    )
    release_list = (list_folder / published.file_name(USITC_HTS_RELEASE_LIST)).read_bytes()

    stored = set(complete_releases(raw_table_folder(USITC_HTS_SOURCE, USITC_HTS_TABLE, data_root)))
    for release in releases_wanted(release_list, TRADE_DOCUMENTS_START, today):
        if release["start"] in stored:
            continue
        try:
            result = extract_release(client, release, data_root)
        except (ExtractError, httpx.HTTPError) as error:
            result = ExtractResult(f"{LABEL} {release['name']}", "failed", message=str(error))
        log.info(result.describe())
        results.append(result)
    return results
