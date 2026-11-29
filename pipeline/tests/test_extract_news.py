"""Tests for the news extractor (Canada.ca news releases and backgrounders).

These run offline: instead of Canada.ca, the extractor talks to a small fake
that serves a made-up news list, made-up article pages and a robots.txt.
"""

import json
import zipfile
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest

from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    complete_batches,
    raw_batch_folder,
    raw_table_folder,
)
from public_spend_tracker_pipeline.common.settings import (
    BACKGROUNDERS,
    CANADA_NEWS,
    CITE_ONLY,
    ENGLISH,
    FRENCH,
    NEWS_COOL_DOWN_SECONDS,
    NEWS_COOL_DOWNS,
    NEWS_NOT_ARTICLES_IN_A_ROW,
    NEWS_PAGE_ATTEMPTS,
    NEWS_PAGE_WAIT_SECONDS,
    NEWS_PAGES_PER_RUN,
    NEWS_RECENT_DAYS,
    NEWS_RELEASES,
    NEWS_WEEKLY_COOL_DOWNS,
)
from public_spend_tracker_pipeline.extract import news
from public_spend_tracker_pipeline.extract.files import ExtractResult
from public_spend_tracker_pipeline.extract.news import (
    FAILED,
    GONE,
    NEWS_TABLE,
    NOT_AN_ARTICLE,
    PAGES_FILE_NAME,
    REFUSED,
    SAVED,
    extract_all,
    extract_source,
    page_file_name,
)

API_HOST = "api.io.canada.ca"
SITE = "https://www.canada.ca"
FIRST_RUN = datetime(2026, 11, 30, 15, 0, tzinfo=UTC)
SECOND_RUN = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
THIRD_RUN = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
FOURTH_RUN = datetime(2026, 12, 21, 15, 0, tzinfo=UTC)

ARTICLE_PAGE = (
    '<!DOCTYPE html>\n<html><head><meta name="dcterms.title" content="{title}"/>'
    "<title>{title}</title></head><body>Article text.</body></html>"
)
MAINTENANCE_PAGE = (
    "<!DOCTYPE html>\n<html><head><title>Canada.ca - Service unavailable</title>"
    "</head><body>Try again later.</body></html>"
)
ROBOTS_ALLOW_ALL = "User-agent: *\nDisallow: /en/sr/srb.html\n"


def link(number: int, language: str = ENGLISH) -> str:
    """A made-up article address on Canada.ca."""
    return f"{SITE}/{language}/department-finance/news/2026/11/article-{number}.html"


def entry(number: int, day: int, language: str = ENGLISH) -> dict:
    """A made-up entry in the news list, published at noon on a November or December day."""
    month, day = (11, day) if day <= 30 else (12, day - 30)
    return {
        "link": link(number, language),
        "publishedDate": f"2026-{month:02d}-{day:02d}T12:00:00-05:00",
        "title": f"Article {number}",
        "teaser": "A teaser we never publish.",
    }


class FakeCanada:
    """Stands in for Canada.ca's news API and site, and records what was asked for.

    lists         The news list for each (kind, language).
    gone          Links that answer 404.
    moved         Links that redirect, mapped to where they go.
    interrupt_at  A link whose download is interrupted (as if by Ctrl-C).
    silent_for    How many page requests in a row, from now, get no answer.
    """

    def __init__(self, lists=None, robots=ROBOTS_ALLOW_ALL):
        self.lists: dict[tuple[str, str], list[dict]] = lists or {}
        self.robots = robots
        self.gone: set[str] = set()
        self.moved: dict[str, str] = {}
        self.interrupt_at: str | None = None
        self.list_is_down = False
        self.site_is_down = False
        self.silent_for = 0
        self.list_requests: list[httpx.URL] = []
        self.page_requests: list[str] = []

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.answer), follow_redirects=True)

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == API_HOST:
            return self.answer_list(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=self.robots)
        return self.answer_page(request)

    def answer_list(self, request: httpx.Request) -> httpx.Response:
        self.list_requests.append(request.url)
        if self.list_is_down:
            return httpx.Response(200, html=MAINTENANCE_PAGE)
        language = request.url.path.split("/")[-2]
        entries = self.lists.get((request.url.params["type"], language), [])
        since = request.url.params.get("publishedDate>")
        if since:
            entries = [item for item in entries if item["publishedDate"][:10] >= since]
        entries = sorted(entries, key=lambda item: item["publishedDate"], reverse=True)
        return httpx.Response(200, json={"feed": {"entry": entries}})

    def answer_page(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.page_requests.append(url)
        if url == self.interrupt_at:
            raise KeyboardInterrupt
        if self.silent_for:
            self.silent_for -= 1
            raise httpx.ReadTimeout("no answer", request=request)
        if self.site_is_down:
            return httpx.Response(200, html=MAINTENANCE_PAGE)
        if url in self.gone:
            return httpx.Response(404, html=MAINTENANCE_PAGE)
        if url in self.moved:
            return httpx.Response(301, headers={"Location": self.moved[url]})
        return httpx.Response(200, html=ARTICLE_PAGE.format(title=url.rsplit("/", 1)[-1]))


def news_releases(*entries: dict) -> dict:
    return {(NEWS_RELEASES, ENGLISH): list(entries)}


def run(fake, tmp_path, now, source=CANADA_NEWS, **options):
    """Run the extractor once against the fake, recording its pauses."""
    pauses = []
    with fake.client() as client:
        result = extract_source(client, source, tmp_path, wait=pauses.append, now=now, **options)
    return result, pauses


def batches(tmp_path, source=CANADA_NEWS) -> list[str]:
    return complete_batches(raw_table_folder(source.name, NEWS_TABLE, tmp_path))


def manifest(tmp_path, batch_id, source=CANADA_NEWS) -> dict:
    folder = raw_batch_folder(source.name, NEWS_TABLE, batch_id, tmp_path)
    return json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))


def statuses(tmp_path) -> dict[str, list[str]]:
    """Every outcome recorded for each link, across all batches, oldest first."""
    found: dict[str, list[str]] = {}
    for batch_id in batches(tmp_path):
        for page in manifest(tmp_path, batch_id)["pages"]:
            found.setdefault(page["link"], []).append(page["status"])
    return found


def test_first_run_saves_the_whole_list_and_every_page(tmp_path):
    fake = FakeCanada(
        {
            (NEWS_RELEASES, ENGLISH): [entry(1, 20), entry(2, 21), entry(3, 22)],
            (BACKGROUNDERS, ENGLISH): [entry(4, 22)],
        }
    )
    result, _ = run(fake, tmp_path, FIRST_RUN)

    assert result.status == "downloaded"
    assert result.message.startswith("4 new articles listed; 4 pages saved in 1 batch")
    assert batches(tmp_path) == ["20261130-150000-001"]
    folder = raw_batch_folder("canada_news", NEWS_TABLE, "20261130-150000-001", tmp_path)
    assert sorted(path.name for path in folder.iterdir()) == [
        MANIFEST_FILE_NAME,
        "listing-backgrounders-en.json",
        "listing-newsreleases-en.json",
        PAGES_FILE_NAME,
    ]
    with zipfile.ZipFile(folder / PAGES_FILE_NAME) as pages:
        assert sorted(pages.namelist()) == sorted(page_file_name(link(n)) for n in (1, 2, 3, 4))
        assert b"article-3.html" in pages.read(page_file_name(link(3)))

    record = manifest(tmp_path, "20261130-150000-001")
    assert record["reuse"] == CITE_ONLY
    assert record["licence_url"] == "https://www.canada.ca/en/transparency/terms.html"
    assert [listing["since"] for listing in record["listings"]] == [None, None]
    assert {page["status"] for page in record["pages"]} == {SAVED}
    assert all(len(page["sha256"]) == 64 for page in record["pages"])


def test_the_first_list_is_the_whole_history_in_english_only(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20)))
    run(fake, tmp_path, FIRST_RUN)

    assert {url.path for url in fake.list_requests} == {"/io-server/gc/news/en/v2"}
    assert all("publishedDate>" not in url.params for url in fake.list_requests)
    assert {url.params["type"] for url in fake.list_requests} == {NEWS_RELEASES, BACKGROUNDERS}


def test_french_is_downloaded_once_its_language_is_added(tmp_path):
    bilingual = replace(CANADA_NEWS, languages=(ENGLISH, FRENCH))
    fake = FakeCanada(
        {
            (NEWS_RELEASES, ENGLISH): [entry(1, 20)],
            (NEWS_RELEASES, FRENCH): [entry(1, 20, FRENCH)],
        }
    )
    result, _ = run(fake, tmp_path, FIRST_RUN, source=bilingual)

    assert result.message.startswith("2 new articles listed; 2 pages saved")
    assert "/io-server/gc/news/fr/v2" in {url.path for url in fake.list_requests}
    assert link(1, FRENCH) in fake.page_requests


def test_pages_come_newest_first_with_a_pause_before_each(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20), entry(2, 22), entry(3, 21)))
    _, pauses = run(fake, tmp_path, FIRST_RUN)

    assert fake.page_requests == [link(2), link(3), link(1)]
    assert pauses == [NEWS_PAGE_WAIT_SECONDS] * 3


def test_a_later_run_asks_only_for_recent_articles_and_downloads_only_new_pages(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20), entry(2, 22)))
    run(fake, tmp_path, FIRST_RUN)
    fake.lists[(NEWS_RELEASES, ENGLISH)].append(entry(3, 23))
    fake.list_requests.clear()
    fake.page_requests.clear()

    result, _ = run(fake, tmp_path, SECOND_RUN)

    assert result.message.startswith("1 new articles listed; 1 pages saved")
    asked = {url.params["type"]: url.params.get("publishedDate>") for url in fake.list_requests}
    assert asked == {NEWS_RELEASES: "2026-11-21", BACKGROUNDERS: None}  # a day before the newest
    assert fake.page_requests == [link(3)]
    newest = manifest(tmp_path, batches(tmp_path)[-1])
    assert [page["link"] for page in newest["pages"]] == [link(3)]


def test_nothing_new_saves_nothing(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20)))
    run(fake, tmp_path, FIRST_RUN)

    result, _ = run(fake, tmp_path, SECOND_RUN)

    assert result.status == "already_current"
    assert len(batches(tmp_path)) == 1


def test_pages_are_saved_in_batches_with_the_lists_in_the_first_only(tmp_path):
    fake = FakeCanada(news_releases(*(entry(n, 20 + n) for n in range(1, 6))))
    result, _ = run(fake, tmp_path, FIRST_RUN, pages_per_batch=2)

    assert result.message.startswith("5 new articles listed; 5 pages saved in 3 batches")
    saved = batches(tmp_path)
    assert saved == [f"20261130-150000-00{n}" for n in (1, 2, 3)]
    assert [len(manifest(tmp_path, batch)["pages"]) for batch in saved] == [2, 2, 1]
    assert [len(manifest(tmp_path, batch)["listings"]) for batch in saved] == [2, 0, 0]


def test_a_page_limit_stops_a_run_and_the_next_run_carries_on(tmp_path):
    fake = FakeCanada(news_releases(*(entry(n, 20 + n) for n in range(1, 5))))
    result, _ = run(fake, tmp_path, FIRST_RUN, max_pages=2)
    assert result.message.endswith("2 pages saved in 1 batch; 0 not saved; 2 still to download")

    result, _ = run(fake, tmp_path, SECOND_RUN, max_pages=2)

    assert result.message == (
        "0 new articles listed; 2 pages saved in 1 batch; 0 not saved; 0 still to download"
    )
    assert set(statuses(tmp_path)) == {link(n) for n in range(1, 5)}
    assert manifest(tmp_path, batches(tmp_path)[-1])["listings"] == []


def test_an_interrupted_batch_is_lost_but_earlier_batches_are_kept(tmp_path):
    fake = FakeCanada(news_releases(*(entry(n, 20 + n) for n in range(1, 6))))
    fake.interrupt_at = link(2)  # the fourth page, so in the second batch of three pages

    with pytest.raises(KeyboardInterrupt):
        run(fake, tmp_path, FIRST_RUN, pages_per_batch=3)

    assert batches(tmp_path) == ["20261130-150000-001"]
    table_folder = raw_table_folder("canada_news", NEWS_TABLE, tmp_path)
    assert [path.name for path in table_folder.iterdir()] == ["batch=20261130-150000-001"]

    fake.interrupt_at = None
    fake.page_requests.clear()
    result, _ = run(fake, tmp_path, SECOND_RUN)

    assert fake.page_requests == [link(2), link(1)]
    assert result.message.endswith("2 pages saved in 1 batch; 0 not saved; 0 still to download")


def test_pages_forbidden_by_robots_or_off_the_site_are_refused(tmp_path):
    elsewhere = {**entry(3, 22), "link": "https://example.com/news/article-3.html"}
    fake = FakeCanada(
        news_releases(entry(1, 20), entry(2, 21), elsewhere, entry(4, 23)),
        robots="User-agent: *\nDisallow: /en/department-finance/news/2026/11/article-2.html\n",
    )
    fake.moved[link(4)] = "https://example.com/somewhere-else.html"

    run(fake, tmp_path, FIRST_RUN)

    assert statuses(tmp_path) == {
        link(4): [REFUSED],
        "https://example.com/news/article-3.html": [REFUSED],
        link(2): [REFUSED],
        link(1): [SAVED],
    }
    assert fake.page_requests == [link(4), link(1)]  # the refused ones never asked for


def test_a_gone_page_is_tried_again_until_the_attempt_limit(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20), entry(2, 21)))
    fake.gone.add(link(2))

    for now in (FIRST_RUN, SECOND_RUN, THIRD_RUN):
        run(fake, tmp_path, now)
    result, _ = run(fake, tmp_path, FOURTH_RUN)

    assert statuses(tmp_path) == {link(2): [GONE] * NEWS_PAGE_ATTEMPTS, link(1): [SAVED]}
    assert result.status == "already_current"


def test_a_web_page_instead_of_the_list_fails_clearly(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20)))
    fake.list_is_down = True

    with fake.client() as client:
        [result] = extract_all(client, data_root=tmp_path, wait=lambda seconds: None)

    assert result.status == "failed"
    assert 'Canada.ca sent a web page ("Canada.ca - Service unavailable")' in result.message
    assert "try again later" in result.message
    assert batches(tmp_path) == []


def test_the_run_stops_and_keeps_what_it_has_when_the_site_seems_down(tmp_path):
    count = NEWS_NOT_ARTICLES_IN_A_ROW + 3
    fake = FakeCanada(news_releases(*(entry(n, n) for n in range(1, count + 1))))
    fake.site_is_down = True

    result, _ = run(fake, tmp_path, FIRST_RUN)

    assert result.status == "failed"
    assert result.message.startswith(
        f"stopped: {NEWS_NOT_ARTICLES_IN_A_ROW} pages in a row were not articles "
        "(the last: Canada.ca - Service unavailable)"
    )
    [batch] = batches(tmp_path)
    record = manifest(tmp_path, batch)
    statuses_saved = [page["status"] for page in record["pages"]]
    assert statuses_saved == [NOT_AN_ARTICLE] * NEWS_NOT_ARTICLES_IN_A_ROW
    assert record["pages_file"] is None
    assert len(record["listings"]) == 2  # the list is kept, so the next run knows every article


def test_a_list_that_reaches_the_limit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(news, "NEWS_LISTING_LIMIT", 2)
    fake = FakeCanada(news_releases(entry(1, 20), entry(2, 21)))

    with fake.client() as client:
        [result] = extract_all(client, data_root=tmp_path, wait=lambda seconds: None)

    assert result.status == "failed"
    assert "may be cut short" in result.message


def test_a_redirect_within_the_site_is_followed(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20)))
    fake.moved[link(1)] = link(9)

    run(fake, tmp_path, FIRST_RUN)

    [page] = manifest(tmp_path, batches(tmp_path)[0])["pages"]
    assert page["status"] == SAVED
    assert page["final_url"] == link(9)
    assert fake.page_requests == [link(1), link(9)]


def test_a_silent_site_gets_a_cool_down_and_the_same_page_is_asked_for_again(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20), entry(2, 21)))
    fake.silent_for = 2  # the first page goes unanswered twice, then the site is back

    result, pauses = run(fake, tmp_path, FIRST_RUN)

    assert result.status == "downloaded"
    assert fake.page_requests == [link(2), link(2), link(2), link(1)]
    assert pauses == [NEWS_PAGE_WAIT_SECONDS, NEWS_COOL_DOWN_SECONDS, NEWS_COOL_DOWN_SECONDS,
                      NEWS_PAGE_WAIT_SECONDS]  # fmt: skip
    assert statuses(tmp_path) == {link(2): [SAVED], link(1): [SAVED]}


def test_the_run_stops_when_the_site_stays_silent_through_every_cool_down(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20), entry(2, 21), entry(3, 22)))
    run(fake, tmp_path, FIRST_RUN, max_pages=1)  # one page saved earlier
    fake.silent_for = 100

    result, pauses = run(fake, tmp_path, SECOND_RUN)

    assert result.status == "failed"
    assert result.message.startswith(
        f"stopped: www.canada.ca did not answer after {NEWS_COOL_DOWNS} cool-downs of "
        f"{NEWS_COOL_DOWN_SECONDS // 60} minutes (the last: ReadTimeout)"
    )
    assert pauses == [NEWS_PAGE_WAIT_SECONDS] + [NEWS_COOL_DOWN_SECONDS] * NEWS_COOL_DOWNS
    assert statuses(tmp_path) == {link(3): [SAVED], link(2): [FAILED]}


# --- The weekly download -------------------------------------------------------------


def published_on(entry_: dict, day: str) -> dict:
    """An entry published on another day (YYYY-MM-DD), at noon."""
    return {**entry_, "publishedDate": f"{day}T12:00:00-05:00"}


def test_the_weekly_download_only_fetches_recent_articles(tmp_path):
    old = published_on(entry(1, 1), "2026-09-15")  # 76 days before the run
    fake = FakeCanada(news_releases(old, entry(2, 25)))

    result, _ = run(fake, tmp_path, FIRST_RUN, recent_days=NEWS_RECENT_DAYS)

    assert fake.page_requests == [link(2)]
    assert result.message.endswith("0 still to download (and 1 older pages, left to the backfill)")
    result, _ = run(fake, tmp_path, SECOND_RUN)  # the backfill fetches the old one
    assert fake.page_requests == [link(2), link(1)]


def test_the_weekly_download_gives_up_after_its_cool_downs(tmp_path):
    fake = FakeCanada(news_releases(entry(1, 20), entry(2, 21)))
    fake.silent_for = 100

    result, pauses = run(fake, tmp_path, FIRST_RUN, cool_downs=NEWS_WEEKLY_COOL_DOWNS)

    assert result.status == "failed"
    assert pauses == [NEWS_PAGE_WAIT_SECONDS] + [NEWS_COOL_DOWN_SECONDS] * NEWS_WEEKLY_COOL_DOWNS


def test_extract_all_weekly_uses_the_weekly_limits(tmp_path, monkeypatch):
    asked = []

    def record(*args, **options):
        asked.append(options)
        return ExtractResult("canada_news", "already_current")

    monkeypatch.setattr(news, "extract_source", record)

    extract_all(httpx.Client(), data_root=tmp_path, weekly=True)
    extract_all(httpx.Client(), data_root=tmp_path)

    weekly, backfill = asked
    assert (weekly["max_pages"], weekly["recent_days"], weekly["cool_downs"]) == (
        NEWS_PAGES_PER_RUN, NEWS_RECENT_DAYS, NEWS_WEEKLY_COOL_DOWNS
    )  # fmt: skip
    assert "max_pages" not in backfill and "recent_days" not in backfill
