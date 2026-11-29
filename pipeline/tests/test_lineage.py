"""Tests for "pst lineage": the page tracing a build from its downloads to the site.

Each test writes a small made-up build manifest and one download manifest, so
nothing is built. The made-up build has:

    download  cofog_consolidated (two releases)
    staged    cofog_consolidated, one dataset per release
    model     jurisdictions (reads cofog_consolidated), spending (reads both),
              elections (no inputs) and retired_table (no longer in the code)
"""

import hashlib
import json

from public_spend_tracker_pipeline.common.paths import (
    BUILD_MANIFEST_FILE_NAME,
    MANIFEST_FILE_NAME,
    current_build_file,
    serving_build_folder,
)
from public_spend_tracker_pipeline.common.settings import REPOSITORY_ROOT
from public_spend_tracker_pipeline.release.lineage import (
    EXPORT,
    LINEAGE_FILE_NAME,
    SERVING,
    Node,
    _tables_read,
    column_order,
    read_lineage,
    render_page,
    write_lineage,
)

BUILD_ID = "20261126-153000"
COMMIT = "abc1234def5678"
SERVING_SQL = "CREATE VIEW spending_measures AS SELECT * FROM spending;\n"
OLDER, NEWER = "2024-11-28", "2025-11-27"


def check(name, passed=True):
    return {"name": name, "passed": passed, "detail": "no bad rows" if passed else "2 bad rows"}


def staged(release, rows):
    return {
        "name": "cofog_consolidated",
        "stage": "staged",
        "description": "Spending by function, every government combined",
        "release": release,
        "inputs": [],
        "rows": rows,
        "file": f"staged/dataset=cofog_consolidated/release={release}/data.parquet",
        "sha256": "1" * 64,
        "checks": [check("cofog_consolidated: has rows")],
    }


def model(name, inputs, checks=None, description="A model dataset"):
    return {
        "name": name,
        "stage": "model",
        "description": description,
        "release": None,
        "inputs": inputs,
        "rows": 14,
        "file": f"model/dataset={name}/build={BUILD_ID}/data.parquet",
        "sha256": "2" * 64,
        "checks": checks or [check(f"{name}: has rows")],
    }


def make_build(data_root, uncommitted=False, serving_sha=None, spending_checks=None):
    """Write the made-up build's manifest and its download manifests."""
    for release in (OLDER, NEWER):
        folder = data_root / "raw" / "source=statcan" / "table=10100005" / f"release={release}"
        folder.mkdir(parents=True)
        (folder / MANIFEST_FILE_NAME).write_text(
            json.dumps(
                {
                    "title_en": "CCOFOG by consolidated government component",
                    "release_time": f"{release}T08:30",
                    "fetched_at": f"{release}T10:00:00+00:00",
                    "files": [
                        {
                            "name": "10100005-eng.zip",
                            "language": "en",
                            "size_bytes": 1234,
                            "url": "https://www150.statcan.gc.ca/n1/tbl/csv/10100005-eng.zip",
                            "sha256": "ab" * 32,
                        }
                    ],
                }
            ),  # fmt: skip
            encoding="utf-8",
        )
    manifest = {
        "build_id": BUILD_ID,
        "started_at": "2026-11-26T15:30:00+00:00",
        "finished_at": "2026-11-26T15:30:03+00:00",
        "code": {"git_commit": COMMIT, "uncommitted_changes": uncommitted},
        "versions": {"python": "3.13.0", "duckdb": "2.0.0"},
        "sources": [
            {
                "source_id": "statcan-10100005",
                "table_name": "cofog_consolidated",
                "release": NEWER,
                "fetched_at": f"{NEWER}T10:00:00+00:00",
                "files": [],
            }
        ],  # fmt: skip
        "datasets": [
            staged(OLDER, 100),
            staged(NEWER, 120),
            model("jurisdictions", ["cofog_consolidated"]),
            model("spending", ["cofog_consolidated", "jurisdictions"], spending_checks),
            model("elections", []),
            model("retired_table", ["jurisdictions"], description="<b>old</b> & gone"),
        ],
        "database": {"file": f"serving/build={BUILD_ID}/fiscal.duckdb", "sha256": "3" * 64},
        "serving": {
            "sql_file": "schema/serving.sql",
            "sha256": serving_sha or hashlib.sha256(SERVING_SQL.encode()).hexdigest(),
            "checks": [check("spending_measures: has rows")],
        },
    }
    folder = serving_build_folder(BUILD_ID, data_root)
    folder.mkdir(parents=True)
    (folder / BUILD_MANIFEST_FILE_NAME).write_text(json.dumps(manifest), encoding="utf-8")


def files_at_commit(commit, path):
    """A stand-in for git: the build's commit has serving.sql and one transformer module."""
    assert commit == COMMIT
    if path == "schema/serving.sql":
        return SERVING_SQL
    if path.endswith("model_reference.py"):
        return "import x\n\n\nclass Jurisdictions(Transformer):\n    name = 'jurisdictions'\n"
    return None


def lineage_of(tmp_path, **options):
    make_build(tmp_path, **options)
    return read_lineage(BUILD_ID, tmp_path, REPOSITORY_ROOT, files_at_commit)


def test_graph_runs_from_downloads_to_the_site(tmp_path):
    lineage = lineage_of(tmp_path)
    edges = set(lineage.edges)
    assert ("raw--cofog_consolidated", "staged--cofog_consolidated") in edges
    assert ("staged--cofog_consolidated", "model--jurisdictions") in edges
    assert ("model--jurisdictions", "model--spending") in edges
    assert ("model--spending", SERVING) in edges
    assert (SERVING, EXPORT) in edges
    # One staged box for the dataset, however many releases it has.
    assert [n for n in lineage.nodes if n.startswith("staged--")] == ["staged--cofog_consolidated"]


def test_model_datasets_are_placed_in_build_order(tmp_path):
    nodes = lineage_of(tmp_path).nodes
    assert nodes["raw--cofog_consolidated"].column == 0
    assert nodes["staged--cofog_consolidated"].column == 1
    assert nodes["model--jurisdictions"].column == 2
    assert nodes["model--elections"].column == 2
    assert nodes["model--spending"].column == 3
    assert nodes[SERVING].column == 4
    assert nodes[EXPORT].column == 5


def test_details_show_every_release_file_and_check(tmp_path):
    nodes = lineage_of(tmp_path).nodes
    raw = nodes["raw--cofog_consolidated"]
    title, columns, rows = raw.tables[0]
    assert [row[0] for row in rows] == [OLDER, NEWER]
    assert rows[0][2] == "https://www150.statcan.gc.ca/n1/tbl/csv/10100005-eng.zip"
    assert rows[0][3] == "ab" * 6  # the fingerprint, shortened
    staged_node = nodes["staged--cofog_consolidated"]
    assert staged_node.subtitle == "2 releases, 120 rows"
    assert [c["release"] for c in staged_node.checks] == [OLDER, NEWER]


def test_code_is_taken_from_the_builds_commit(tmp_path):
    nodes = lineage_of(tmp_path).nodes
    jurisdictions = nodes["model--jurisdictions"].code[0]
    assert jurisdictions.text.startswith("class Jurisdictions(Transformer):")
    assert "commit abc1234" in jurisdictions.note
    # spending's module is not at the made-up commit: the current code is shown, and says so.
    spending = nodes["model--spending"].code[0]
    assert "class Spending" in spending.text
    assert "current code" in spending.note


def test_serving_sql_is_compared_with_the_fingerprint_recorded(tmp_path):
    serving = lineage_of(tmp_path).nodes[SERVING]
    assert serving.code[0].text == SERVING_SQL
    assert "matches the one the build recorded" in serving.code[0].note
    assert ("Views", "spending_measures") in serving.facts


def test_a_changed_serving_sql_is_flagged(tmp_path):
    serving = lineage_of(tmp_path, serving_sha="9" * 64).nodes[SERVING]
    assert "does NOT match" in serving.code[0].note


def test_notes_for_the_reviewer(tmp_path):
    lineage = lineage_of(tmp_path, uncommitted=True)
    notes = " ".join(lineage.notes)
    assert "uncommitted changes" in notes
    # In the code but not in the build (the made-up build lacks most datasets).
    assert "news_items" in notes and "ridings" in notes
    assert "no longer in the code: retired_table" in notes
    assert (
        "This dataset is not in the current code." in lineage.nodes["model--retired_table"].warnings
    )


def test_failed_checks_are_noted(tmp_path):
    lineage = lineage_of(tmp_path, spending_checks=[check("spending: no gaps", passed=False)])
    assert "Failed checks: spending: no gaps." in lineage.notes


def test_a_dataset_without_inputs_says_so(tmp_path):
    warnings = lineage_of(tmp_path).nodes["model--elections"].warnings
    assert any("Declares no inputs" in warning for warning in warnings)


def test_the_page_escapes_text_and_has_every_box(tmp_path):
    lineage = lineage_of(tmp_path)
    page = render_page(lineage)
    assert "<b>old</b>" not in page
    assert "&lt;b&gt;old&lt;/b&gt; &amp; gone" in page
    for node_id in lineage.nodes:
        assert f"data-id='{node_id}'" in page
    assert '"raw--cofog_consolidated", "staged--cofog_consolidated"' in page
    assert "Candidate: not approved" in page


def test_the_page_says_when_the_build_is_approved(tmp_path):
    make_build(tmp_path)
    current_build_file(tmp_path).write_text(json.dumps({"build_id": BUILD_ID}), encoding="utf-8")
    lineage = read_lineage(BUILD_ID, tmp_path, REPOSITORY_ROOT, files_at_commit)
    assert lineage.approved
    assert "Approved: the site shows this build" in render_page(lineage)


def test_write_lineage_saves_the_page_in_the_build_folder(tmp_path, capsys):
    make_build(tmp_path)
    assert write_lineage(tmp_path) == 0
    page = serving_build_folder(BUILD_ID, tmp_path) / LINEAGE_FILE_NAME
    assert page.is_file()
    assert str(page) in capsys.readouterr().out


def test_write_lineage_to_another_file(tmp_path):
    make_build(tmp_path)
    out = tmp_path / "pages" / "lineage.html"
    assert write_lineage(tmp_path, BUILD_ID, out) == 0
    assert out.read_text(encoding="utf-8").startswith("<!doctype html>")


def test_no_page_without_a_complete_build(tmp_path, capsys):
    assert write_lineage(tmp_path) == 1
    assert write_lineage(tmp_path, "20991231-000000") == 1
    assert "No lineage page made" in capsys.readouterr().out


def test_boxes_are_ordered_to_keep_lines_short():
    nodes = {
        "a": Node("a", "raw", "a", "", column=0),
        "b": Node("b", "raw", "b", "", column=0),
        "y": Node("y", "staged", "y", "", column=1),
        "x": Node("x", "staged", "x", "", column=1),
    }
    # a feeds x and b feeds y, but the boxes start crossed: y is listed first.
    order = column_order(nodes, [("a", "x"), ("b", "y")])
    assert order == [["a", "b"], ["x", "y"]]


def test_tables_read_by_a_query():
    query = "SELECT * FROM spending s JOIN jurisdictions j ON s.j = j.code FROM spending"
    assert _tables_read(query) == ["spending", "jurisdictions"]
