"""Download new releases from every source: what "pst extract" runs.

Runs each source's extractor in turn with one connection and one log file. A
failure in one source does not stop the others, but makes the whole run count
as failed, so "pst update" will not build from data that may be out of date.

News is downloaded only when asked for ("pst extract --news"), because it is
collected once a week rather than every day. "pst backfill-news" downloads the
whole history of news pages, however long that takes.
"""

from __future__ import annotations

import logging
from pathlib import Path

from public_spend_tracker_pipeline.common.http_client import open_client
from public_spend_tracker_pipeline.common.logs import start_logging, stop_logging
from public_spend_tracker_pipeline.common.paths import new_build_id
from public_spend_tracker_pipeline.common.settings import DATA_ROOT, NEWS_PAGES_PER_RUN
from public_spend_tracker_pipeline.extract import news, published, statcan
from public_spend_tracker_pipeline.extract.files import ExtractResult

log = logging.getLogger(__name__)

SUCCESS = 0
FAILURE = 1


def run_extract(data_root: Path = DATA_ROOT, news_too: bool = False) -> int:
    """Extract every source into a data folder and report. Returns 1 if anything failed, else 0.

    news_too  Also download news, up to settings.NEWS_PAGES_PER_RUN pages.
    """
    log_path = start_logging("extract", new_build_id(), data_root)
    try:
        with open_client() as client:
            results = statcan.extract_all(client, data_root=data_root)
            results += published.extract_all(client, data_root=data_root)
            if news_too:
                results += news.extract_all(
                    client, data_root=data_root, max_pages=NEWS_PAGES_PER_RUN
                )
        return _report(results, log_path)
    finally:
        stop_logging()


def run_backfill_news(data_root: Path = DATA_ROOT) -> int:
    """Download every news page not held yet, with no limit. Safe to stop and run again."""
    log_path = start_logging("backfill-news", new_build_id(), data_root)
    try:
        with open_client() as client:
            return _report(news.extract_all(client, data_root=data_root), log_path)
    finally:
        stop_logging()


def _report(results: list[ExtractResult], log_path: Path) -> int:
    """Log how many downloads failed, if any. Returns the exit code."""
    failed = [result for result in results if result.status == "failed"]
    if failed:
        log.error(f"{len(failed)} of {len(results)} downloads failed. Log: {log_path}")
        return FAILURE
    return SUCCESS
