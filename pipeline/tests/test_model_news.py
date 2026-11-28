"""Tests for news_items: one row per news article, as a citation, with no text.

The batches are made by the real extractor talking to the fake Canada.ca from
test_extract_news, serving the made-up page from test_news_pages.
"""

import logging
from datetime import date, datetime

import duckdb
import pytest
from test_extract_news import FIRST_RUN, SECOND_RUN, FakeCanada, entry, link, news_releases
from test_news_pages import PAGE

from public_spend_tracker_pipeline.build.run import run_build
from public_spend_tracker_pipeline.common.paths import (
    DATABASE_FILE_NAME,
    complete_batches,
    raw_batch_folder,
    raw_table_folder,
)
from public_spend_tracker_pipeline.common.settings import CANADA_NEWS, NEWS_RELEASES
from public_spend_tracker_pipeline.extract.news import NEWS_TABLE, extract_source
from public_spend_tracker_pipeline.transform.base import layout_matches
from public_spend_tracker_pipeline.transform.model_news import NewsItems
from public_spend_tracker_pipeline.transform.model_sources import Sources, batch_day

ARTICLE_SENTENCE = "The Government of Canada announced"


class FakeCanadaWithFullPages(FakeCanada):
    """The fake Canada.ca, answering every article with the full made-up page."""

    def answer_page(self, request):
        response = super().answer_page(request)
        if response.status_code == 200 and b"dcterms.title" in response.content:
            return type(response)(200, content=PAGE, headers={"Content-Type": "text/html"})
        return response


def download(fake, data_root, now=FIRST_RUN):
    with fake.client() as client:
        extract_source(client, CANADA_NEWS, data_root, wait=lambda seconds: None, now=now)


def batch_folders(data_root):
    ids = complete_batches(raw_table_folder(CANADA_NEWS.name, NEWS_TABLE, data_root))
    return [raw_batch_folder(CANADA_NEWS.name, NEWS_TABLE, batch, data_root) for batch in ids]


def make_news_items(data_root):
    db = duckdb.connect()
    news = NewsItems([(CANADA_NEWS, batch_folders(data_root))])
    news.transform(db).create(news.name)
    return db, news


@pytest.fixture
def downloaded(tmp_path):
    fake = FakeCanadaWithFullPages(news_releases(entry(1, 20), entry(2, 21)))
    fake.gone.add(link(1))
    download(fake, tmp_path)
    return tmp_path


def test_one_row_per_article_with_the_page_facts(downloaded):
    db, _ = make_news_items(downloaded)
    rows = db.sql("""
        SELECT link, source_id, language, type, title, published_at, published_date,
               departments, ministers, other_language_link, page_saved
        FROM news_items ORDER BY link
    """).fetchall()
    assert rows == [
        (link(1), "canada_news", "en", NEWS_RELEASES, "Article 1",
         datetime(2026, 11, 20, 17, 0), date(2026, 11, 20), [], [], None, False),
        (link(2), "canada_news", "en", NEWS_RELEASES, "Article 2",
         datetime(2026, 11, 21, 17, 0), date(2026, 11, 21),
         ["Department of Finance Canada", "Bank of Canada"],
         ["Hon. Jane Doe, P.C.", "Hon. John Roe"],
         "https://www.canada.ca/fr/ministere-finances/nouvelles/a.html", True),
    ]  # fmt: skip


def test_no_column_holds_article_text(downloaded):
    db, news = make_news_items(downloaded)
    assert layout_matches(db, news).passed
    every_value = " ".join(str(row) for row in db.sql("SELECT * FROM news_items").fetchall())
    assert ARTICLE_SENTENCE not in every_value


def test_the_newest_list_gives_the_title(tmp_path):
    fake = FakeCanadaWithFullPages(news_releases(entry(1, 20)))
    download(fake, tmp_path)
    fake.lists[(NEWS_RELEASES, "en")] = [{**entry(1, 20), "title": "Article 1, corrected"},
                                         entry(2, 21)]  # fmt: skip
    download(fake, tmp_path, SECOND_RUN)

    db, _ = make_news_items(tmp_path)
    titles = db.sql("SELECT title FROM news_items ORDER BY link").fetchall()
    assert titles == [("Article 1, corrected",), ("Article 2",)]


def test_the_checks_pass_on_good_rows(downloaded):
    db, news = make_news_items(downloaded)
    results = news.checks(db)
    assert all(result.passed for result in results), results


def test_a_link_off_the_site_fails_a_check(downloaded):
    db, news = make_news_items(downloaded)
    db.sql("UPDATE news_items SET link = 'https://example.com/a.html' WHERE page_saved")
    failed = [result.name for result in news.checks(db) if not result.passed]
    assert failed == ["news_items: every canada_news link is on www.canada.ca"]


def test_the_build_never_logs_or_saves_article_text(downloaded, caplog):
    caplog.set_level(logging.DEBUG)
    serving = run_build([], [NewsItems([(CANADA_NEWS, batch_folders(downloaded))])],
                        build_id="20261130-160000", data_root=downloaded)  # fmt: skip

    assert ARTICLE_SENTENCE not in caplog.text
    with duckdb.connect(str(serving / DATABASE_FILE_NAME), read_only=True) as db:
        saved = " ".join(str(row) for row in db.sql("SELECT * FROM news_items").fetchall())
    assert ARTICLE_SENTENCE not in saved


def test_the_news_source_is_listed_in_sources(downloaded):
    [newest] = batch_folders(downloaded)[-1:]
    db = duckdb.connect()
    sources = Sources([], [], [(CANADA_NEWS, newest)])
    sources.transform(db).create("sources")
    row = db.sql("""
        SELECT source_id, publisher, title_en, release, url_en, url_fr, licence_url
        FROM sources
    """).fetchall()
    assert row == [
        ("canada_news", "Government of Canada",
         "Government of Canada news releases and backgrounders", date(2026, 11, 30),
         "https://www.canada.ca/en/news.html", "https://www.canada.ca/fr/nouvelles.html",
         "https://www.canada.ca/en/transparency/terms.html"),
    ]  # fmt: skip


def test_batch_day():
    assert batch_day("20261130-150012-001") == date(2026, 11, 30)
