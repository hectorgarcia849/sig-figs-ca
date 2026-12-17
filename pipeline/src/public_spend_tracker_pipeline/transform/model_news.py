"""News articles, as citations: what the site may show about each one, and no text.

One dataset, news_items, with one row per article in every news source's
stored lists. It holds what a citation needs (title, date, publisher's
department, type and link) plus a few facts the page gives about itself, for
filtering and research: ministers, topics and the link to the other language.

It never holds an article's words beyond its title: the sources' terms allow
citing, not reproducing (see settings.CITE_ONLY), and the build never reads an
article's text at all (it uses news_pages.read_page_facts). The text is only
read into the private library on the owner's laptop (library.py).

Like the sources dataset, it reads the downloaded batches directly: the runner
hands it each news source's batch folders.

    link                 The article's address: the key.
    source_id            Which news source, e.g. "canada_news".
    language             "en" or "fr".
    type                 The kind of article, in the source's words, e.g. "newsreleases".
    title                As the source's newest list gives it.
    published_at         When it was published, in UTC.
    published_date       The day it was published, in the source's own time zone
                         (Ottawa for Canada.ca), as its list writes it.
    departments          Who published it, e.g. ["Department of Finance Canada"].
    ministers            The ministers it names as responsible.
    topics               The page's subject terms.
    other_language_link  The same article in the other official language.
    page_saved           Whether we hold the page: if not, only the list's facts
                         (link, type, title, date) are known.
    batch                The download batch whose list last named it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from public_spend_tracker_pipeline.common.paths import MODEL
from public_spend_tracker_pipeline.common.settings import NewsSource
from public_spend_tracker_pipeline.extract.news import NEWS_TABLE, stored_articles, with_pages
from public_spend_tracker_pipeline.transform.base import (
    CheckResult,
    Layout,
    Transformer,
    expect_no_rows,
    has_rows,
    no_duplicate_keys,
    no_missing_values,
    sql_table,
    sql_text,
)
from public_spend_tracker_pipeline.transform.news_pages import read_page_facts

# The columns, in order, with their types.
COLUMNS = {
    "link": "VARCHAR",
    "source_id": "VARCHAR",
    "language": "VARCHAR",
    "type": "VARCHAR",
    "title": "VARCHAR",
    "published_at": "TIMESTAMP",
    "published_date": "DATE",
    "departments": "VARCHAR[]",
    "ministers": "VARCHAR[]",
    "topics": "VARCHAR[]",
    "other_language_link": "VARCHAR",
    "page_saved": "BOOLEAN",
    "batch": "VARCHAR",
}

# Rows are added to the work table this many at a time, so no single SQL
# statement grows too large.
ROWS_PER_INSERT = 1_000

# The work table the rows are gathered in before the dataset is made from it.
WORK_TABLE = "news_items_rows"


class NewsItems(Transformer):
    """One row per news article, with what a citation needs, from the stored batches.

    news_batches  Each news source with its complete batch folders, oldest first.
    """

    name = "news_items"
    description = "News articles as citations: title, date, department, type and link"
    stage = MODEL
    reads = (NEWS_TABLE,)
    # The batch changes whenever a list names an article again; nothing else does.
    layout = Layout(
        keys=("link",),
        tracked=(
            "source_id", "language", "type", "title", "published_at", "published_date",
            "departments", "ministers", "topics", "other_language_link", "page_saved",
        ),
        ignored=("batch",),
    )  # fmt: skip

    def __init__(self, news_batches: Sequence[tuple[NewsSource, list[Path]]] = ()) -> None:
        self.news_batches = news_batches

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        """Gather a row per article in a work table, then make the dataset from it."""
        columns = ", ".join(f"{name} {kind}" for name, kind in COLUMNS.items())
        db.sql(f"CREATE OR REPLACE TEMP TABLE {WORK_TABLE} ({columns})")
        rows = [row for source, folders in self.news_batches for row in _rows(source, folders)]
        for start in range(0, len(rows), ROWS_PER_INSERT):
            chunk = rows[start : start + ROWS_PER_INSERT]
            db.sql(f"INSERT INTO {WORK_TABLE} {sql_table(list(COLUMNS), chunk)}")
        return db.sql(f"SELECT * FROM {WORK_TABLE} ORDER BY published_at DESC, link")

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """One row per link, the citation facts filled in, and each source's rules kept."""
        results = [
            has_rows(db, self.name),
            no_duplicate_keys(db, self.name, self.layout.keys),
            no_missing_values(
                db,
                self.name,
                ["source_id", "language", "type", "title", "published_at", "published_date"],
            ),
        ]
        today = datetime.now(UTC).date()
        for source, _ in self.news_batches:
            mine = f"SELECT * FROM {self.name} WHERE source_id = {sql_text(source.name)}"
            kinds = ", ".join(sql_text(kind) for kind in source.types)
            languages = ", ".join(sql_text(language) for language in source.languages)
            results += [
                expect_no_rows(
                    db,
                    f"{self.name}: every {source.name} link is on {source.page_host}",
                    f"""{mine} AND NOT starts_with(
                        link, {sql_text(f"https://{source.page_host}/")})""",
                ),
                expect_no_rows(
                    db,
                    f"{self.name}: every {source.name} article is a kind and language we collect",
                    f"{mine} AND (type NOT IN ({kinds}) OR language NOT IN ({languages}))",
                ),
                expect_no_rows(
                    db,
                    f"{self.name}: every {source.name} date is between "
                    f"{source.history_starts} and today",
                    f"""{mine} AND published_date NOT BETWEEN
                        DATE {sql_text(source.history_starts.isoformat())}
                        AND DATE {sql_text(today.isoformat())} + 1""",
                ),
            ]
        return results


def _rows(source: NewsSource, batch_folders: list[Path]) -> list[tuple]:
    """One row per article in a source's batches (in no particular order).

    Only the page's facts are read, never its text.
    """
    rows = []
    for stored, page in with_pages(stored_articles(source, batch_folders)):
        article = stored.article
        facts = read_page_facts(page, article.language) if page is not None else None
        rows.append(
            (
                article.link,
                source.name,
                article.language,
                article.type,
                article.title,
                _utc(article.published),
                article.published_date,
                facts.departments if facts else (),
                facts.ministers if facts else (),
                facts.topics if facts else (),
                facts.other_language_link if facts else None,
                page is not None,
                stored.batch,
            )
        )
    return rows


def _utc(published: str) -> str:
    """A publication time with its time zone, written in UTC: "2026-11-25 21:15:02"."""
    moment = datetime.fromisoformat(published).astimezone(UTC)
    return moment.strftime("%Y-%m-%d %H:%M:%S")
