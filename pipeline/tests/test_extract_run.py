"""Tests for "pst extract": which failures stop "pst update" from building.

The extractors the registry calls are replaced by stand-ins that report a
result without going online.
"""

import contextlib
import logging

import pytest

from public_spend_tracker_pipeline import registry
from public_spend_tracker_pipeline.extract import run as extract_run
from public_spend_tracker_pipeline.extract.files import ExtractResult
from public_spend_tracker_pipeline.extract.run import FAILURE, SUCCESS, run_extract

DOWNLOADED = ExtractResult("10100005 cofog_consolidated", "downloaded")
FAILED = ExtractResult("10100005 cofog_consolidated", "failed", message="site down")
NEWS_STOPPED = ExtractResult("canada_news", "failed", message="stopped: no answer")


@pytest.fixture
def stand_ins(monkeypatch):
    """Replace every extractor; returns a dict to set what each one reports."""
    results = {"statcan": [DOWNLOADED], "published": [], "news": []}
    monkeypatch.setattr(extract_run, "open_client", contextlib.nullcontext)
    for module in ("statcan", "published", "news"):
        monkeypatch.setattr(
            getattr(registry, module),
            "extract_all",
            lambda *args, module=module, **options: results[module],
        )
    return results


def test_incomplete_weekly_news_is_a_warning_not_a_failure(stand_ins, tmp_path, caplog):
    stand_ins["news"] = [NEWS_STOPPED]
    with caplog.at_level(logging.WARNING):
        assert run_extract(tmp_path, news_too=True) == SUCCESS
    assert "canada_news: the news download is incomplete" in caplog.text


def test_a_failed_statistics_canada_download_still_fails_the_run(stand_ins, tmp_path):
    stand_ins["statcan"] = [FAILED]
    assert run_extract(tmp_path, news_too=True) == FAILURE


def test_news_is_left_out_unless_asked_for(stand_ins, tmp_path, caplog):
    stand_ins["news"] = [NEWS_STOPPED]
    with caplog.at_level(logging.WARNING):
        assert run_extract(tmp_path) == SUCCESS
    assert "news download" not in caplog.text
