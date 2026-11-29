"""Store the USITC tariff database files the owner downloads by hand, and remind them to.

Run it from the repository root with:

    uv run pst research-extract --only usitc_tariff_database

usitc.gov refuses downloads by programs, so the owner downloads each year's
zip from settings.USITC_TARIFF_DATABASE_PAGE and unzips it into

    data/research/manual/usitc_tariff_database/tariff_data_2026/   (one folder per year)

This step stores each year's text file (the .txt; the .xlsx copy is not
needed) as a release, the way every other download is stored:

    data/research/raw/source=usitc_tariff_database/table=tariff_database_2026/release=2026-11-28/
        tariff_database_2026.txt
        _manifest.json   when it was downloaded, the publisher's date on the
                         file, its fingerprint, and the citation USITC asks for

A release is dated the day the file was downloaded: the day this step runs,
or the day given with "--accessed" (run it the day you download, or give the
day). The files' own dates are USITC's publication dates (unzipping keeps
them), recorded in the manifest as publisher_file_date. A file whose contents
match the year's newest release is left alone, so the step can run any time.
When USITC revises a year and the new file is downloaded, it becomes a new
release; the older one is kept.

reminders() says when it is time to download again (see settings).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    complete_releases,
    manual_folder,
    raw_release_folder,
    raw_table_folder,
)
from public_spend_tracker_pipeline.common.settings import (
    TARIFF_DATABASE_REVISED_YEARS,
    TARIFF_DATABASE_REVISION_MONTH,
    TARIFF_DATABASE_STALE_DAYS,
    US_PUBLIC_DOMAIN,
    US_PUBLIC_DOMAIN_URL,
    USITC_TARIFF_DATABASE_CITATION,
    USITC_TARIFF_DATABASE_FIRST_YEAR,
    USITC_TARIFF_DATABASE_PAGE,
    USITC_TARIFF_DATABASE_SOURCE,
    usitc_tariff_database_file,
)
from public_spend_tracker_pipeline.extract.files import (
    DownloadedFile,
    ExtractError,
    ExtractResult,
    new_release_folder,
)

log = logging.getLogger(__name__)

YEAR_FOLDER = re.compile(r"^tariff_data_(\d{4})$")
TEXT_SUFFIX = ".txt"


class TariffDatabaseError(ExtractError):
    """A year's folder does not hold the file we expect."""


@dataclass(frozen=True)
class YearFile:
    """One year's downloaded text file: its year, path and the day it was downloaded."""

    year: int
    path: Path
    accessed: date


def file_sha256(path: Path) -> str:
    fingerprint = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            fingerprint.update(chunk)
    return fingerprint.hexdigest()


def citation(accessed: date) -> str:
    """USITC's citation for a file downloaded on a given day."""
    return USITC_TARIFF_DATABASE_CITATION.format(
        accessed=f"{accessed:%B} {accessed.day}, {accessed.year}"
    )


def year_files(folder: Path, accessed: date | None = None) -> list[YearFile]:
    """Every year's text file in the manual folder, oldest year first.

    Raises TariffDatabaseError if a year's folder has no text file, or more than one.
    """
    found = []
    if not folder.is_dir():
        return found
    for year_folder in sorted(folder.iterdir()):
        match = YEAR_FOLDER.match(year_folder.name)
        if not match or not year_folder.is_dir():
            continue
        texts = [p for p in year_folder.iterdir() if p.suffix.lower() == TEXT_SUFFIX
                 and not p.name.startswith(("~$", "."))]  # fmt: skip
        if len(texts) != 1:
            raise TariffDatabaseError(
                f"{year_folder} should hold exactly one .txt file (the tariff database's text "
                f"version); it holds {len(texts)}"
            )
        found.append(YearFile(int(match[1]), texts[0], accessed or datetime.now(UTC).date()))
    return found


def newest(table: str, root: Path) -> tuple[date, dict] | None:
    """A year's newest stored release and its manifest; None if there is none."""
    releases = complete_releases(raw_table_folder(USITC_TARIFF_DATABASE_SOURCE, table, root))
    if not releases:
        return None
    folder = raw_release_folder(USITC_TARIFF_DATABASE_SOURCE, table, releases[-1], root)
    return releases[-1], json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))


def store_year(year_file: YearFile, root: Path) -> ExtractResult:
    """Store one year's file as a release, unless the newest release already has these contents."""
    source_file = usitc_tariff_database_file(year_file.year)
    label = f"{USITC_TARIFF_DATABASE_SOURCE} {source_file.name}"
    sha256 = file_sha256(year_file.path)
    stored = newest(source_file.name, root)
    if stored and stored[1]["files"][0]["sha256"] == sha256:
        return ExtractResult(label, "already_current", stored[0])
    release = year_file.accessed
    if stored and release <= stored[0]:
        raise TariffDatabaseError(
            f"{year_file.path} has new contents but is dated {release}, not after the stored "
            f"release of {stored[0]}. Give the day it was downloaded with --accessed."
        )
    folder = raw_release_folder(USITC_TARIFF_DATABASE_SOURCE, source_file.name, release, root)
    with new_release_folder(folder) as temp:
        shutil.copy2(year_file.path, temp / year_file.path.name)
        published = datetime.fromtimestamp(year_file.path.stat().st_mtime).date()
        manifest = {
            "source": USITC_TARIFF_DATABASE_SOURCE,
            "publisher": source_file.publisher,
            "table_name": source_file.name,
            "purpose": source_file.purpose,
            "year": year_file.year,
            "release": release.isoformat(),
            "accessed_on": release.isoformat(),
            "publisher_file_date": published.isoformat(),
            "downloaded_by_hand_from": USITC_TARIFF_DATABASE_PAGE,
            "citation": citation(release),
            "listing_url": USITC_TARIFF_DATABASE_PAGE,
            "licence": US_PUBLIC_DOMAIN,
            "licence_url": US_PUBLIC_DOMAIN_URL,
            "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "files": [
                DownloadedFile(year_file.path.name, "en", USITC_TARIFF_DATABASE_PAGE, sha256,
                               year_file.path.stat().st_size).__dict__
            ],
        }  # fmt: skip
        text = json.dumps(manifest, indent=2, ensure_ascii=False)
        (temp / MANIFEST_FILE_NAME).write_text(text + "\n", encoding="utf-8")
    return ExtractResult(
        label, "downloaded", release, f"stored release {release} (downloaded {release})"
    )


def reminders(root: Path, today: date | None = None) -> list[str]:
    """What the owner should download again, if anything: a new file each month, and
    after the June revision, the previous three years again."""
    today = today or datetime.now(UTC).date()
    accessed = {}
    for year in range(USITC_TARIFF_DATABASE_FIRST_YEAR, today.year + 1):
        stored = newest(usitc_tariff_database_file(year).name, root)
        if stored:
            accessed[year] = stored[0]
    where = (
        f"{USITC_TARIFF_DATABASE_PAGE}, unzipped into "
        f"data/research/manual/{USITC_TARIFF_DATABASE_SOURCE}/"
    )
    if not accessed:
        return [
            f"USITC tariff database: nothing stored yet. Download the years you need from {where}"
        ]
    notes = []
    latest = max(accessed.values())
    if (today - latest).days > TARIFF_DATABASE_STALE_DAYS:
        notes.append(
            f"USITC tariff database: the newest download is from {latest} "
            f"({(today - latest).days} days ago). Download {today.year}'s file again from {where}"
        )
    if today.month >= TARIFF_DATABASE_REVISION_MONTH:
        revision = date(today.year, TARIFF_DATABASE_REVISION_MONTH, 1)
        years = range(today.year - TARIFF_DATABASE_REVISED_YEARS, today.year)
        old = [str(y) for y in years if y in accessed and accessed[y] < revision]
        if old:
            notes.append(
                f"USITC tariff database: USITC revises the previous "
                f"{TARIFF_DATABASE_REVISED_YEARS} years every June; download "
                f"{', '.join(old)} again (their newest copies are from before {revision}) "
                f"from {where}"
            )
    return notes


def extract_tariff_database(root: Path, accessed: date | None = None) -> list[ExtractResult]:
    """Store every year's file that changed. root is the research folder."""
    results = []
    for year_file in year_files(manual_folder(USITC_TARIFF_DATABASE_SOURCE, root), accessed):
        try:
            result = store_year(year_file, root)
        except (ExtractError, OSError) as error:
            label = f"{USITC_TARIFF_DATABASE_SOURCE} tariff_database_{year_file.year}"
            result = ExtractResult(label, "failed", message=str(error))
        log.info(result.describe())
        results.append(result)
    return results
