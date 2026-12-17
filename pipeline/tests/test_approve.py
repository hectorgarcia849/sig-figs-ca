"""Tests for approving a build (data/serving/current.json)."""

from datetime import UTC, datetime

import pytest
from fakes import fake_build, read_json

from public_spend_tracker_pipeline.common.paths import current_build_file
from public_spend_tracker_pipeline.release.approve import (
    ApprovalError,
    approve,
    approve_build,
    approved_build,
    newest_complete_build,
)

OLDER = "20261115-070145"
NEWER = "20261116-152117"
UNFINISHED = "20261116-170000"
APPROVED_AT = datetime(2026, 11, 16, 18, 2, 11, tzinfo=UTC)


@pytest.fixture
def data_root(tmp_path):
    fake_build(OLDER, tmp_path, manifest={})
    fake_build(NEWER, tmp_path, manifest={})
    fake_build(UNFINISHED, tmp_path)  # no manifest: the build stopped part way
    return tmp_path


def record(data_root):
    return read_json(current_build_file(data_root))


def test_newest_complete_build_skips_unfinished_ones(data_root):
    assert newest_complete_build(data_root) == NEWER


def test_no_complete_build_gives_a_clear_error(tmp_path):
    with pytest.raises(ApprovalError, match="no complete build yet"):
        newest_complete_build(tmp_path)


def test_nothing_is_approved_at_first(data_root):
    assert approved_build(data_root) is None


def test_approving_records_the_build_and_time(data_root):
    assert approve(data_root=data_root, now=APPROVED_AT) == NEWER
    assert record(data_root) == {
        "build_id": NEWER,
        "approved_at": "2026-11-16T18:02:11+00:00",
        "replaces": None,
    }
    assert approved_build(data_root) == NEWER


def test_an_older_build_can_be_approved_to_roll_back(data_root):
    approve(NEWER, data_root)
    approve(OLDER, data_root)
    assert record(data_root)["build_id"] == OLDER
    assert record(data_root)["replaces"] == NEWER


def test_an_unfinished_build_is_refused_and_the_approval_kept(data_root):
    approve(OLDER, data_root)
    with pytest.raises(ApprovalError, match="not complete"):
        approve(UNFINISHED, data_root)
    assert approved_build(data_root) == OLDER


def test_no_temporary_file_is_left_behind(data_root):
    approve(data_root=data_root)
    assert [path.name for path in current_build_file(data_root).parent.glob(".*")] == []


def test_approve_build_returns_0_and_logs_the_change(data_root, caplog):
    assert approve_build(data_root) == 0
    assert f"Approved build {NEWER} (was: none)" in caplog.text


def test_approve_build_returns_1_when_there_is_no_build(tmp_path):
    assert approve_build(tmp_path) == 1
    assert approved_build(tmp_path) is None
