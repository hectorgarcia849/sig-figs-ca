"""Tests for deciding whether a new build is needed (pst update)."""

from datetime import date

from fakes import fake_batch, fake_build, fake_release

from public_spend_tracker_pipeline.build.needed import reasons_to_build
from public_spend_tracker_pipeline.common.settings import CANADA_NEWS, STATCAN_TABLES

RELEASE = date(2025, 11, 27)
NEWER = date(2026, 11, 26)
BUILD = "20261116-164845"


def download(data_root, table, release):
    fake_release("statcan", table.product_id, release, data_root)


def make_build(data_root, build_id, releases, extra_sources=()):
    """A complete build that used these releases of each table (and any extra sources)."""
    sources = [
        {"table_name": table.name, "release": release.isoformat()}
        for table, release in releases.items()
    ]
    manifest = {"build_id": build_id, "sources": [*sources, *extra_sources]}
    fake_build(build_id, data_root, manifest=manifest)


def every_table_downloaded(data_root):
    for table in STATCAN_TABLES:
        download(data_root, table, RELEASE)
    return dict.fromkeys(STATCAN_TABLES, RELEASE)


def test_a_build_is_needed_when_there_is_none(tmp_path):
    every_table_downloaded(tmp_path)
    assert reasons_to_build(tmp_path) == ["there is no complete build yet"]


def test_no_build_is_needed_when_the_newest_build_uses_every_download(tmp_path):
    make_build(tmp_path, BUILD, every_table_downloaded(tmp_path))
    assert reasons_to_build(tmp_path) == []


def test_a_new_release_needs_a_build(tmp_path):
    make_build(tmp_path, BUILD, every_table_downloaded(tmp_path))
    first = STATCAN_TABLES[0]
    download(tmp_path, first, NEWER)
    assert reasons_to_build(tmp_path) == [
        f"{first.name}: release 2026-11-26 is not in build {BUILD} (it used 2025-11-27)"
    ]


def test_an_unfinished_build_does_not_count(tmp_path):
    releases = every_table_downloaded(tmp_path)
    make_build(tmp_path, BUILD, releases)
    first = STATCAN_TABLES[0]
    download(tmp_path, first, NEWER)
    fake_build("20261126-153000", tmp_path)  # failed: no manifest
    assert len(reasons_to_build(tmp_path)) == 1  # still compared with the last complete build


def news_batch(data_root, batch_id):
    fake_batch(CANADA_NEWS.name, "news", batch_id, data_root)


def test_a_new_news_batch_needs_a_build(tmp_path):
    releases = every_table_downloaded(tmp_path)
    news_batch(tmp_path, "20261130-150000-001")
    news = {"table_name": "canada_news", "release": "20261130-150000-001"}
    make_build(tmp_path, BUILD, releases, extra_sources=[news])
    assert reasons_to_build(tmp_path) == []

    news_batch(tmp_path, "20261207-150000-001")
    assert reasons_to_build(tmp_path) == [
        f"canada_news: news batch 20261207-150000-001 is not in build {BUILD} "
        "(it used 20261130-150000-001)"
    ]
