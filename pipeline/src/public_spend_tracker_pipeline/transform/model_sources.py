"""The sources every figure links to.

One dataset, sources, with one row per Statistics Canada table, Elections
Canada file and news source used in the build: its official titles, the release we used, links
to where it is published, its licence, and fingerprints of the exact files we
downloaded. Statistics Canada tables also have a table number and a permanent
citation link (DOI); the other published files (Elections Canada, Natural
Resources Canada) have neither, so those are empty. A news source's release is
the day of its newest download batch, and its fingerprint is that of the
batch's manifest, which lists the fingerprint of every page in it.

It is read from the download manifests rather than from other datasets, so
like the staged transformers it is handed the release folders by the runner.

Its main check enforces the promise that every figure links to its source:
every source and release used in the datasets listed in DATASETS_WITH_FIGURES
must appear here. Those datasets are listed as inputs so this runs last.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path

import duckdb

from public_spend_tracker_pipeline.common.paths import MANIFEST_FILE_NAME, MODEL
from public_spend_tracker_pipeline.common.settings import (
    ENGLISH,
    ENGLISH_AND_FRENCH,
    FRENCH,
    NewsSource,
    PublishedFile,
    StatCanTable,
)
from public_spend_tracker_pipeline.transform.base import (
    CheckResult,
    Layout,
    Transformer,
    expect_no_rows,
    no_duplicate_keys,
    no_missing_values,
    sql_table,
    sql_text,
)
from public_spend_tracker_pipeline.transform.statcan_sql import source_id

PUBLISHER = "Statistics Canada"
LICENCE = "Open Government Licence – Canada"
LICENCE_URL = "https://open.canada.ca/en/open-government-licence-canada"

# Statistics Canada shows each table in "views"; 01 is the table's default view.
# Table 10100005 is written 10-10-0005-01 and its pages use pid=1010000501.
DEFAULT_VIEW = "01"
TABLE_PAGE_URL = "https://www150.statcan.gc.ca/t1/tbl1/{language}/tv.action?pid={pid}"
DOI_URL = "https://doi.org/10.25318/{pid}-eng"

# The datasets whose rows must each have a source: each has source_id and
# release columns.
DATASETS_WITH_FIGURES = (
    "spending",
    "municipal_transfers",
    "context",
    "ridings",
    "election_districts",
    "election_candidates",
)

COLUMNS = (
    "source_id",
    "publisher",
    "table_number",
    "title_en",
    "title_fr",
    "release",
    "fetched_at",
    "url_en",
    "url_fr",
    "doi",
    "sha256_en",
    "sha256_fr",
    "licence",
    "licence_url",
)


class Sources(Transformer):
    """One row per Statistics Canada table and other published file used, from its manifest.

    fetched_at is when we downloaded it, in UTC.

    releases            Each Statistics Canada table with the folder of the
                        release used. The runner passes the same releases the
                        staged datasets were built from.
    published_releases  The same for each other published file.
    news_batches        Each news source with the folder of its newest batch.
    """

    name = "sources"
    description = "The tables and files behind every figure, with links and fingerprints"
    stage = MODEL
    inputs = DATASETS_WITH_FIGURES
    # The fingerprints are tracked: a file that changes without a new release
    # is worth seeing. The download time changes on every download.
    layout = Layout(
        keys=("source_id",),
        tracked=(
            "publisher", "table_number", "title_en", "title_fr", "release", "url_en", "url_fr",
            "doi", "sha256_en", "sha256_fr", "licence", "licence_url",
        ),
        ignored=("fetched_at",),
    )  # fmt: skip

    def __init__(
        self,
        releases: Sequence[tuple[StatCanTable, Path]],
        published_releases: Sequence[tuple[PublishedFile, Path]] = (),
        news_batches: Sequence[tuple[NewsSource, Path]] = (),
    ) -> None:
        self.releases = releases
        self.published_releases = published_releases
        self.news_batches = news_batches

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        """Read each manifest and write one row per table or file."""
        rows = [_source_row(table, folder) for table, folder in self.releases]
        rows += [_published_row(file, folder) for file, folder in self.published_releases]
        rows += [_news_row(source, folder) for source, folder in self.news_batches]
        return db.sql(f"""
            -- Download time, stored as UTC without a time zone so any tool can read it.
            SELECT * REPLACE (
                CAST(fetched_at AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS fetched_at
            )
            FROM ({sql_table(COLUMNS, rows)})
            ORDER BY source_id
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """Unique, filled in, and every figure in the build has its source here."""
        used = "\nUNION\n".join(
            f"SELECT DISTINCT {sql_text(dataset)} AS dataset, source_id, release FROM {dataset}"
            for dataset in DATASETS_WITH_FIGURES
        )
        return [
            no_duplicate_keys(db, self.name, self.layout.keys),
            no_missing_values(db, self.name, ["title_en", "title_fr", "url_en", "sha256_en"]),
            expect_no_rows(
                db,
                f"{self.name}: every figure's source and release is listed",
                f"""SELECT * FROM ({used}) AS used
                    WHERE NOT EXISTS (
                        SELECT 1 FROM {self.name} AS s
                        WHERE s.source_id = used.source_id AND s.release = used.release
                    )""",
            ),
        ]


def _source_row(table: StatCanTable, release_folder: Path) -> tuple:
    """One row of the sources dataset, from a release's manifest."""
    manifest = json.loads((release_folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
    fingerprints = {file["language"]: file["sha256"] for file in manifest["files"]}
    pid = table.product_id + DEFAULT_VIEW
    return (
        source_id(table.name),
        PUBLISHER,
        table_number(table.product_id),
        manifest["title_en"],
        manifest["title_fr"],
        date.fromisoformat(manifest["release_time"][:10]),
        manifest["fetched_at"],
        TABLE_PAGE_URL.format(language=ENGLISH, pid=pid),
        TABLE_PAGE_URL.format(language=FRENCH, pid=pid),
        DOI_URL.format(pid=pid),
        fingerprints.get(ENGLISH),
        fingerprints.get(FRENCH),
        LICENCE,
        LICENCE_URL,
    )


def _published_row(source_file: PublishedFile, release_folder: Path) -> tuple:
    """One row of the sources dataset for another published file, from its manifest.

    A file with both languages in it has one fingerprint, given for both.
    """
    manifest = json.loads((release_folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
    downloaded = manifest["files"][0]
    fingerprint = downloaded["sha256"]
    return (
        source_file.source_id,
        source_file.publisher,
        None,  # no table number
        source_file.title_en,
        source_file.title_fr,
        date.fromisoformat(manifest["release"]),
        manifest["fetched_at"],
        source_file.listing_url,
        source_file.listing_url_fr,
        None,  # no DOI
        fingerprint if downloaded["language"] in (ENGLISH, ENGLISH_AND_FRENCH) else None,
        fingerprint if downloaded["language"] in (FRENCH, ENGLISH_AND_FRENCH) else None,
        manifest["licence"],
        manifest["licence_url"],
    )


def _news_row(source: NewsSource, batch_folder: Path) -> tuple:
    """One row of the sources dataset for a news source, from its newest batch's manifest."""
    manifest_text = (batch_folder / MANIFEST_FILE_NAME).read_bytes()
    manifest = json.loads(manifest_text)
    return (
        source.name,
        source.publisher,
        None,  # no table number
        source.title_en,
        source.title_fr,
        batch_day(manifest["batch"]),
        manifest["fetched_at"],
        source.home_url,
        source.home_url_fr,
        None,  # no DOI
        hashlib.sha256(manifest_text).hexdigest(),
        None,  # one manifest covers every language
        manifest["licence"],
        manifest["licence_url"],
    )


def batch_day(batch_id: str) -> date:
    """The day a download batch was made, from its ID: "20261130-150012-001" -> 2026-11-30."""
    return datetime.strptime(batch_id[:8], "%Y%m%d").date()


def table_number(product_id: str) -> str:
    """Statistics Canada's written table number: "10100005" -> "10-10-0005-01"."""
    return f"{product_id[0:2]}-{product_id[2:4]}-{product_id[4:8]}-{DEFAULT_VIEW}"
