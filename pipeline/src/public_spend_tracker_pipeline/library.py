"""The private news library: the text of every saved news article, searchable.

For the owner's own research (finding articles to cite, background for
insights), and later for a research assistant. Never published:

    It is made on the owner's laptop by "pst library", from the downloaded
        pages (data/raw/source=<news source>/...), and saved as
        data/library/library.duckdb, replacing the one before.
    "pst sync" never copies it, so it never reaches the bucket, and GitHub
        never makes one. The downloaded pages are the permanent copy, so it
        can always be made again (about a minute).
    Nothing that publishes (the build, the release review, the export, the
        site) reads it. A test checks that none of that code mentions it.

Its one table, news_text, has a row per saved page: the article's link,
source, language, kind, title, publication time and day, departments, and its
text as news_pages.read_page() reads it (no menus, page details or contacts).
A full-text index on the title and text lets "pst search" find articles by
their words, best matches first.

The index comes from DuckDB's full-text search extension, which DuckDB
downloads from its own site the first time it is used.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb

from public_spend_tracker_pipeline.common.logs import start_logging, stop_logging
from public_spend_tracker_pipeline.common.paths import (
    complete_batches,
    library_file,
    new_build_id,
    raw_batch_folder,
    raw_table_folder,
)
from public_spend_tracker_pipeline.common.settings import DATA_ROOT, NEWS_SOURCES, NewsSource
from public_spend_tracker_pipeline.extract.news import NEWS_TABLE, stored_articles, with_pages
from public_spend_tracker_pipeline.transform.base import sql_table
from public_spend_tracker_pipeline.transform.news_pages import read_page

log = logging.getLogger(__name__)

SUCCESS = 0
FAILURE = 1

# The library's table and its columns, in order, with their types.
TEXT_TABLE = "news_text"
COLUMNS = {
    "link": "VARCHAR",
    "source_id": "VARCHAR",
    "language": "VARCHAR",
    "type": "VARCHAR",
    "title": "VARCHAR",
    "published_at": "TIMESTAMPTZ",
    "published_date": "DATE",
    "departments": "VARCHAR[]",
    "text": "VARCHAR",
}

# Rows are added this many at a time, so no single SQL statement grows too large.
ROWS_PER_INSERT = 500

# DuckDB's full-text search extension, and the columns it indexes.
SEARCH_EXTENSION = "fts"
INDEXED_COLUMNS = ("title", "text")
# DuckDB names the search function after the table: fts_main_<table>.match_bm25.
MATCH_FUNCTION = f"fts_main_{TEXT_TABLE}.match_bm25"

# While the library is made, it is written to a hidden file next to it, which
# replaces the old library only once it is complete.
WORK_FILE_PREFIX = "."

# How many results "pst search" shows unless asked for more or fewer.
SEARCH_RESULTS = 20


class LibraryError(Exception):
    """The library could not be made or searched. The message says why."""


@dataclass(frozen=True)
class SearchHit:
    """One article found by a search: enough to read it and cite it."""

    published_date: date
    title: str
    departments: list[str]
    link: str
    score: float


# --- Making the library -----------------------------------------------------------


def make_library(data_root: Path = DATA_ROOT, with_index: bool = True) -> Path:
    """Read every saved news page into a new library, and return its path.

    with_index  Add the full-text index (tests of the table itself leave it out,
                as it needs DuckDB's extension).
    """
    destination = library_file(data_root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    work_file = destination.with_name(WORK_FILE_PREFIX + destination.name)
    work_file.unlink(missing_ok=True)
    try:
        with duckdb.connect(str(work_file)) as db:
            columns = ", ".join(f"{name} {kind}" for name, kind in COLUMNS.items())
            db.sql(f"CREATE TABLE {TEXT_TABLE} ({columns})")
            for source in NEWS_SOURCES:
                count = _add_source(db, source, data_root)
                log.info(f"{source.name}: {count:,} articles in the library")
            if with_index:
                _add_index(db)
        os.replace(work_file, destination)
    finally:
        work_file.unlink(missing_ok=True)
    return destination


def _add_source(db: duckdb.DuckDBPyConnection, source: NewsSource, data_root: Path) -> int:
    """Add a row for every saved page of one source. Returns how many."""
    batch_ids = complete_batches(raw_table_folder(source.name, NEWS_TABLE, data_root))
    folders = [raw_batch_folder(source.name, NEWS_TABLE, batch, data_root) for batch in batch_ids]
    rows: list[tuple] = []
    count = 0
    for stored, page in with_pages(stored_articles(source, folders)):
        if page is None:
            continue
        article = stored.article
        read = read_page(page, article.language)
        rows.append(
            (
                article.link,
                source.name,
                article.language,
                article.type,
                article.title,
                article.published,
                article.published_date,
                read.facts.departments,
                read.text,
            )
        )
        if len(rows) == ROWS_PER_INSERT:
            count += _insert(db, rows)
            rows = []
    return count + _insert(db, rows)


def _insert(db: duckdb.DuckDBPyConnection, rows: list[tuple]) -> int:
    """Add rows to the library's table. Returns how many."""
    if rows:
        db.sql(f"INSERT INTO {TEXT_TABLE} {sql_table(list(COLUMNS), rows)}")
    return len(rows)


def _add_index(db: duckdb.DuckDBPyConnection) -> None:
    """Add the full-text index on the articles' titles and text."""
    _load_search_extension(db)
    columns = ", ".join(f"'{column}'" for column in INDEXED_COLUMNS)
    db.sql(f"PRAGMA create_fts_index('{TEXT_TABLE}', 'link', {columns}, overwrite = 1)")


def _load_search_extension(db: duckdb.DuckDBPyConnection) -> None:
    try:
        db.sql(f"INSTALL {SEARCH_EXTENSION}")
        db.sql(f"LOAD {SEARCH_EXTENSION}")
    except duckdb.Error as error:
        raise LibraryError(
            "DuckDB's full-text search extension could not be loaded. DuckDB downloads it "
            f"from its own site the first time, so check the connection. ({error})"
        ) from None


# --- Searching it -------------------------------------------------------------------


def search(query: str, data_root: Path = DATA_ROOT, limit: int = SEARCH_RESULTS) -> list[SearchHit]:
    """The articles that best match some words, best first."""
    path = library_file(data_root)
    if not path.is_file():
        raise LibraryError(f'There is no library at {path}. Make it with "pst library".')
    with duckdb.connect(str(path), read_only=True) as db:
        _load_search_extension(db)
        found = db.execute(
            f"""
            SELECT published_date, title, departments, link, score
            FROM (SELECT *, {MATCH_FUNCTION}(link, ?) AS score
                  FROM {TEXT_TABLE})
            WHERE score IS NOT NULL
            ORDER BY score DESC, published_date DESC
            LIMIT ?
            """,
            [query, limit],
        ).fetchall()
    return [SearchHit(*row) for row in found]


# --- What "pst library" and "pst search" run ----------------------------------------


def run_make_library(data_root: Path = DATA_ROOT) -> int:
    """Make the library, logging how many articles went in. Returns the exit code."""
    log_path = start_logging("library", new_build_id(), data_root)
    try:
        path = make_library(data_root)
        log.info(f"Library saved: {path}")
        return SUCCESS
    except LibraryError as error:
        log.error(f"{error} Log: {log_path}")
        return FAILURE
    finally:
        stop_logging()


def run_search(query: str, data_root: Path = DATA_ROOT, limit: int = SEARCH_RESULTS) -> int:
    """Print the articles that best match some words. Returns the exit code."""
    try:
        hits = search(query, data_root, limit)
    except LibraryError as error:
        print(error)
        return FAILURE
    if not hits:
        print("No articles match.")
    for hit in hits:
        departments = "; ".join(hit.departments) or "department not known"
        print(
            f"{hit.published_date}  {hit.title}\n            {departments}\n            {hit.link}"
        )
    return SUCCESS
