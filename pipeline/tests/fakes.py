"""Made-up downloads and builds for the tests, laid out the way the pipeline lays out real ones.

Every test that needs a download folder, a batch, a Statistics Canada zip or
a build folder makes it here, so the layout on disk (folder names, the
manifest file, the database file) is written once. If the pipeline changes
that layout, only this file changes.

What goes inside (the rows, the manifest's fields) stays with each test:

    write_json, read_json   a JSON file, making its folders as needed
    fake_release            one download of a table or file, with its manifest
    fake_batch              one batch of a batched source (news, documents)
    fake_statcan_release    a whole download of a Statistics Canada table, its zips
                            laid out as Statistics Canada publishes them
    fake_build              a build folder: its database and build manifest
    create_table            one table in a DuckDB database, from its rows

Import them with "from fakes import ...": pytest puts this folder on the path.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

import duckdb

from public_spend_tracker_pipeline.build.run import find_downloads, run_build, transformers_for
from public_spend_tracker_pipeline.common.paths import (
    BUILD_MANIFEST_FILE_NAME,
    DATABASE_FILE_NAME,
    MANIFEST_FILE_NAME,
    RESEARCH_DATABASE_FILE_NAME,
    raw_batch_folder,
    raw_release_folder,
    serving_build_folder,
)
from public_spend_tracker_pipeline.common.settings import ENGLISH, FRENCH, StatCanTable
from public_spend_tracker_pipeline.registry import RESEARCH, Downloads
from public_spend_tracker_pipeline.transform.base import sql_table

# The invisible marker Statistics Canada puts at the start of each CSV file.
UTF8_MARKER = "﻿"

# The character separating values in each language's CSV file.
CSV_DELIMITERS = {ENGLISH: ",", FRENCH: ";"}

# The language part of a Statistics Canada zip's name: 10100005-eng.zip.
ZIP_LANGUAGE_NAMES = {ENGLISH: "eng", FRENCH: "fra"}

# The release date the made-up Statistics Canada downloads use unless a test gives one.
STATCAN_RELEASE = date(2025, 11, 27)

FileContents = Mapping[str, bytes | str]
TableRows = tuple[Sequence[str], Sequence[Sequence[object]]]


# --- JSON files -------------------------------------------------------------------


def write_json(path: Path, data: object) -> Path:
    """Write data as JSON, making the folders it goes in. Returns the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def read_json(path: Path) -> object:
    """The data in a JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


# --- Downloads --------------------------------------------------------------------


def fake_release(
    source: str,
    table: str,
    release: date | str,
    data_root: Path,
    files: FileContents | None = None,
    manifest: Mapping | None = None,
    complete: bool = True,
) -> Path:
    """One download of a table or file, where the extractor would store it. Returns its folder.

    files     the downloaded files, by name (text or bytes)
    manifest  what the download manifest says; empty if not given
    complete  False leaves the manifest out, as an interrupted download does
    """
    if isinstance(release, str):
        release = date.fromisoformat(release)
    folder = raw_release_folder(source, table, release, data_root)
    _fill_download_folder(folder, files, manifest, complete)
    return folder


def fake_batch(
    source: str,
    table: str,
    batch_id: str,
    data_root: Path,
    files: FileContents | None = None,
    manifest: Mapping | None = None,
    complete: bool = True,
) -> Path:
    """One batch of a batched source, where the extractor would store it. Returns its folder.

    Takes the same files, manifest and complete as fake_release.
    """
    folder = raw_batch_folder(source, table, batch_id, data_root)
    _fill_download_folder(folder, files, manifest, complete)
    return folder


def _fill_download_folder(
    folder: Path, files: FileContents | None, manifest: Mapping | None, complete: bool
) -> None:
    """Make the folder, write each file into it, then the manifest if the download is complete."""
    folder.mkdir(parents=True)
    for name, content in (files or {}).items():
        if isinstance(content, str):
            content = content.encode("utf-8")
        (folder / name).write_bytes(content)
    if complete:
        write_json(folder / MANIFEST_FILE_NAME, manifest or {})


# --- Statistics Canada tables -----------------------------------------------------


def _statcan_zip(
    product_id: str, header: Sequence[str], rows: Sequence[Sequence[str]], language: str
) -> bytes:
    """A zip holding one table's CSV, as Statistics Canada publishes it.

    Every value is quoted, the file starts with the UTF-8 marker, and French
    files separate values with ";".
    """
    text = io.StringIO()
    writer = csv.writer(
        text, delimiter=CSV_DELIMITERS[language], quoting=csv.QUOTE_ALL, lineterminator="\n"
    )
    writer.writerows([header, *rows])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"{product_id}.csv", UTF8_MARKER + text.getvalue())
    return buffer.getvalue()


def fake_statcan_release(
    table: StatCanTable,
    data_root: Path,
    english: TableRows,
    french: TableRows | None = None,
    release: date = STATCAN_RELEASE,
) -> Path:
    """A whole download of a Statistics Canada table: its zips and manifest. Returns its folder.

    english and french are each (header, rows); French is left out if not given.
    """
    by_language = {ENGLISH: english} if french is None else {ENGLISH: english, FRENCH: french}
    zip_names = {
        language: f"{table.product_id}-{ZIP_LANGUAGE_NAMES[language]}.zip"
        for language in by_language
    }
    files = {
        zip_names[language]: _statcan_zip(table.product_id, header, rows, language)
        for language, (header, rows) in by_language.items()
    }
    manifest = {
        "source": "statcan",
        "product_id": table.product_id,
        "table_name": table.name,
        "title_en": f"Table {table.product_id}",
        "release_time": f"{release.isoformat()}T08:30",
        "fetched_at": f"{release.isoformat()}T12:00:00+00:00",
        "files": [
            {"name": zip_names[language], "language": language, "sha256": "0" * 64}
            for language in by_language
        ],
    }  # fmt: skip
    return fake_release("statcan", table.product_id, release, data_root, files, manifest)


# --- Builds -----------------------------------------------------------------------


def fake_build(
    build_id: str,
    data_root: Path,
    tables: Mapping[str, TableRows] | None = None,
    manifest: Mapping | None = None,
) -> Path:
    """A build folder, where the build would leave it. Returns the folder.

    tables    the database's tables, each name with its (columns, rows); no
              database is made if not given
    manifest  what the build manifest says. A build without one is
              unfinished, as when a build stops part way.
    """
    folder = serving_build_folder(build_id, data_root)
    folder.mkdir(parents=True)
    if tables is not None:
        with duckdb.connect(str(folder / DATABASE_FILE_NAME)) as db:
            for name, (columns, rows) in tables.items():
                create_table(db, name, columns, rows)
    if manifest is not None:
        write_json(folder / BUILD_MANIFEST_FILE_NAME, manifest)
    return folder


def research_build(
    root: Path,
    build_id: str,
    groups: Sequence[str] | None = None,
    found: Downloads | None = None,
) -> duckdb.DuckDBPyConnection:
    """Run the research build on what is stored in root; returns its database, read-only.

    groups    the download groups to look for (default: all of them)
    found     what to build from, instead of looking in root
    """
    found = found or find_downloads(RESEARCH, root, only=groups)
    staged, model = transformers_for(RESEARCH, found, root)
    folder = run_build(
        staged,
        model,
        found.used(),
        build_id,
        data_root=root,
        database_file_name=RESEARCH_DATABASE_FILE_NAME,
        work_on_disk=True,
    )
    return duckdb.connect(str(folder / RESEARCH_DATABASE_FILE_NAME), read_only=True)


def create_table(
    db: duckdb.DuckDBPyConnection,
    name: str,
    columns: Sequence[str],
    rows: Sequence[Sequence[object]],
) -> None:
    """Make one table in a database from its column names and rows."""
    db.sql(f"CREATE TABLE {name} AS {sql_table(list(columns), list(rows))}")
