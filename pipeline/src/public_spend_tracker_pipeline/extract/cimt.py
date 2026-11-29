"""Download Statistics Canada's yearly trade files (CIMT) for the research build.

Run it from the repository root with:

    uv run pst research-extract

Each year's import and domestic-export zip (settings.cimt_files) is a
published file: it is downloaded and stored as a new release only when its
contents changed (extract/published.py). The files are large (20 to 75 MB
each, about 1.5 GB in all), and past years rarely change, so before
downloading a file this asks the server for its size and date (a HEAD
request, no download). If both match what the newest stored release recorded,
the file is taken as unchanged and not downloaded. If either differs, the file
is downloaded and its fingerprint decides, as for every published file.

The current year's file only appears a few months into the year. Until then
the server answers "not found", which is reported as "not published yet",
not as a failure.

Releases go to the research data folder (paths.research_root), e.g.

    data/research/raw/source=statcan_cimt/table=cimt_imports_2025/release=2026-11-28/
        CIMT-CICM_Imp_2025.zip
        _manifest.json
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from public_spend_tracker_pipeline.common.http_client import open_client
from public_spend_tracker_pipeline.common.logs import start_logging, stop_logging
from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    new_build_id,
    raw_release_folder,
    research_root,
)
from public_spend_tracker_pipeline.common.settings import (
    DATA_ROOT,
    PublishedFile,
    cimt_files,
    cimt_flow_of,
)
from public_spend_tracker_pipeline.extract import published
from public_spend_tracker_pipeline.extract.files import ExtractError, ExtractResult

log = logging.getLogger(__name__)

CONTENT_LENGTH_HEADER = "Content-Length"
NOT_FOUND = 404
SUCCESS = 0
FAILURE = 1


def _label(source_file: PublishedFile) -> str:
    return f"{source_file.source} {source_file.name}"


def unchanged_on_server(
    client: httpx.Client, source_file: PublishedFile, root: Path
) -> tuple[date, bool] | None:
    """Whether the server's size and date for a file match its newest stored release.

    Returns None if the server has no such file (not published yet), otherwise
    (newest stored release, whether it looks unchanged). With nothing stored,
    the answer is never "unchanged".
    """
    response = client.head(source_file.url)
    if response.status_code == NOT_FOUND:
        return None
    response.raise_for_status()
    stored = published.newest_release(source_file, root)
    if stored is None:
        return date.min, False
    folder = raw_release_folder(source_file.source, source_file.name, stored[0], root)
    manifest = json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
    same_size = response.headers.get(CONTENT_LENGTH_HEADER) == str(
        manifest["files"][0]["size_bytes"]
    )
    same_date = response.headers.get(published.LAST_MODIFIED_HEADER) == manifest.get(
        "server_last_modified"
    )
    return stored[0], same_size and same_date


def extract_cimt_file(
    client: httpx.Client,
    source_file: PublishedFile,
    root: Path,
    today: date | None = None,
    this_year: int | None = None,
) -> ExtractResult:
    """Download one CIMT file if it changed. root is the research data folder."""
    label = _label(source_file)
    checked = unchanged_on_server(client, source_file, root)
    if checked is None:
        _, year = cimt_flow_of(source_file)
        if year >= (this_year or datetime.now(UTC).year):
            return ExtractResult(label, "already_current", message="not published yet")
        return ExtractResult(label, "failed", message=f"not found at {source_file.url}")
    stored_release, unchanged = checked
    if unchanged:
        return ExtractResult(label, "already_current", stored_release)
    return published.extract_file(client, source_file, root, today)


def extract_all(
    client: httpx.Client,
    files: tuple[PublishedFile, ...] | None = None,
    root: Path | None = None,
) -> list[ExtractResult]:
    """Extract every CIMT file. A failure on one file does not stop the others."""
    root = root or research_root(DATA_ROOT)
    results = []
    for source_file in files or cimt_files():
        try:
            result = extract_cimt_file(client, source_file, root)
        except (ExtractError, httpx.HTTPError) as error:
            result = ExtractResult(_label(source_file), "failed", message=str(error))
        if result.message == "not published yet":
            log.info(f"{result.label}: not published yet")
        else:
            log.info(result.describe())
        results.append(result)
    return results


def run_research_extract(data_root: Path = DATA_ROOT) -> int:
    """Download every changed CIMT file into the research folder. Returns 1 if any failed."""
    log_path = start_logging("research-extract", new_build_id(), data_root)
    try:
        with open_client() as client:
            results = extract_all(client, root=research_root(data_root))
        failed = [result for result in results if result.status == "failed"]
        if failed:
            log.error(f"{len(failed)} of {len(results)} downloads failed. Log: {log_path}")
            return FAILURE
        return SUCCESS
    finally:
        stop_logging()
