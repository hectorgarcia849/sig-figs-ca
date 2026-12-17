"""Download new releases from every source: what "pst extract" runs.

Runs the downloader of each of the site's source groups (registry.py) in
turn, with one connection and one log file. A
failure in one source does not stop the others, but makes the whole run count
as failed, so "pst update" will not build from data that may be out of date.

News is downloaded only when asked for ("pst extract --news"), because it is
collected once a week rather than every day. That weekly download fetches only
recent articles' pages, and when it stops early (the site stopped answering)
it is a warning, not a failure: the run still builds with the pages that
arrived, and the next week's run tries the rest again. So a quiet Canada.ca
never holds back new Statistics Canada data.

"pst backfill-news" downloads the whole history of news pages, however long
that takes, and does count a stop as a failure.
"""

from __future__ import annotations

import logging
from pathlib import Path

from public_spend_tracker_pipeline.common.http_client import open_client
from public_spend_tracker_pipeline.common.logs import start_logging, stop_logging
from public_spend_tracker_pipeline.common.paths import new_build_id
from public_spend_tracker_pipeline.common.settings import DATA_ROOT
from public_spend_tracker_pipeline.extract import news
from public_spend_tracker_pipeline.extract.files import ExtractResult
from public_spend_tracker_pipeline.registry import SITE, DownloadOptions, groups_of

log = logging.getLogger(__name__)

SUCCESS = 0
FAILURE = 1


def run_extract(data_root: Path = DATA_ROOT, news_too: bool = False) -> int:
    """Extract every source into a data folder and report. Returns 1 if anything failed, else 0.

    news_too  Also do the weekly news download. Incomplete news is logged as
              a warning and does not make the run fail.
    """
    run_id = new_build_id()
    log_path = start_logging("extract", run_id, data_root)
    results: list[ExtractResult] = []
    news_results: list[ExtractResult] = []
    try:
        with open_client() as client:
            for group in groups_of(SITE):
                if group.on_request and not news_too:
                    continue
                group_results = group.download(client, data_root, DownloadOptions(run_id))
                if group.on_request:
                    news_results += group_results
                else:
                    results += group_results
        _warn_about_incomplete_news(news_results)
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


def _warn_about_incomplete_news(results: list[ExtractResult]) -> None:
    """Log a warning for each news source whose weekly download did not finish."""
    for result in results:
        if result.status == "failed":
            log.warning(
                f"{result.label}: the news download is incomplete. This does not stop "
                "the build: it uses the pages that arrived, and the next weekly run "
                "tries the rest again."
            )


def _report(results: list[ExtractResult], log_path: Path) -> int:
    """Log how many downloads failed, if any. Returns the exit code."""
    failed = [result for result in results if result.status == "failed"]
    if failed:
        log.error(f"{len(failed)} of {len(results)} downloads failed. Log: {log_path}")
        return FAILURE
    return SUCCESS
