"""Tests for the research build's Statistics Canada tables: 12-10-0011 and 36-10-0007.

Everything runs offline: made-up downloads laid out like the real ones (an
English zip holding the table's CSV, and a manifest), with a handful of rows.
"""

import csv
import io
import json
import zipfile
from datetime import date

import duckdb
import httpx
import pytest

from public_spend_tracker_pipeline.build.research import (
    find_statcan_releases,
    statcan_transformers,
)
from public_spend_tracker_pipeline.build.run import BuildError, latest_releases, run_build
from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    RESEARCH_DATABASE_FILE_NAME,
    raw_release_folder,
    raw_table_folder,
    serving_build_folder,
)
from public_spend_tracker_pipeline.common.settings import (
    RESEARCH_SOURCES,
    RESEARCH_STATCAN_TABLES,
    STATCAN_RESEARCH_SOURCE,
)
from public_spend_tracker_pipeline.extract import statcan
from public_spend_tracker_pipeline.extract.files import ZIP_SIGNATURE
from public_spend_tracker_pipeline.extract.research import _run_source
from public_spend_tracker_pipeline.release.lineage import read_lineage

TRADE, SERVICES = RESEARCH_STATCAN_TABLES
BUILD_ID = "20261209-120000"
RELEASE = date(2026, 12, 8)

TRADE_HEADER = [
    "REF_DATE", "GEO", "DGUID", "Trade", "Basis", "Seasonal adjustment",
    "Principal trading partners", "UOM", "UOM_ID", "SCALAR_FACTOR", "SCALAR_ID", "VECTOR",
    "COORDINATE", "VALUE", "STATUS", "SYMBOL", "TERMINATED", "DECIMALS",
]  # fmt: skip
SERVICES_HEADER = [
    "REF_DATE", "GEO", "DGUID", "Services by category and by trade", "Countries or regions",
    "UOM", "UOM_ID", "SCALAR_FACTOR", "SCALAR_ID", "VECTOR", "COORDINATE", "VALUE", "STATUS",
    "SYMBOL", "TERMINATED", "DECIMALS",
]  # fmt: skip


def trade_row(month, trade, basis, adjustment, partner, value, vector, symbol=""):
    return [
        month, "Canada", "2021A000011124", trade, basis, adjustment, partner, "Dollars", "81",
        "millions", "6", vector, "1.1.1.1.1", value, "", symbol, "", "1",
    ]  # fmt: skip


def services_row(year, category, country, value, vector, status="", symbol=""):
    return [
        year, "Canada", "2016A000011124", category, country, "Dollars", "81", "millions", "6",
        vector, "1.1.1", value, status, symbol, "", "0",
    ]  # fmt: skip


BOP_SA = ("Balance of payments", "Seasonally adjusted")
TRADE_ROWS = [
    trade_row("1997-01", "Import", "Customs", "Unadjusted", "United States", "13615.3", "v1"),
    trade_row("1997-01", "Import", *BOP_SA, "United States", "13000.1", "v2"),
    trade_row("1997-01", "Export", *BOP_SA, "United States", "16000.2", "v3"),
    trade_row("1997-01", "Trade Balance", *BOP_SA, "United States", "3000.1", "v4"),
    trade_row("2026-10", "Export", *BOP_SA, "United States", "40000.0", "v3", symbol="p"),
]
SERVICES_ROWS = [
    services_row("1990", "Services, exports", "All countries", "22198", "v10"),
    services_row("1990", "Travel, imports", "United States", "5000", "v11"),
    services_row("2024", "Services, balances", "United States", "-1200", "v12", symbol="p"),
    services_row("2024", "Government services, exports", "Bermuda", "", "v13", status="x"),
]


def write_release(root, table, header, rows, release=RELEASE):
    """Store a made-up download of a table where "pst research-extract" would."""
    folder = raw_release_folder(statcan.SOURCE_NAME, table.product_id, release, root)
    folder.mkdir(parents=True)
    text = io.StringIO()
    csv.writer(text, quoting=csv.QUOTE_ALL, lineterminator="\n").writerows([header, *rows])
    zip_name = f"{table.product_id}-eng.zip"
    with zipfile.ZipFile(folder / zip_name, "w") as archive:
        archive.writestr(f"{table.product_id}.csv", "﻿" + text.getvalue())
    manifest = {
        "source": statcan.SOURCE_NAME,
        "product_id": table.product_id,
        "table_name": table.name,
        "title_en": f"Table {table.product_id}",
        "release_time": f"{release.isoformat()}T08:30",
        "fetched_at": "2026-12-09T12:00:00+00:00",
        "files": [{"name": zip_name, "language": "en", "sha256": "0" * 64}],
    }
    (folder / MANIFEST_FILE_NAME).write_text(json.dumps(manifest), encoding="utf-8")


def build(root):
    """Run the research build's Statistics Canada part on whatever is stored in root."""
    releases = find_statcan_releases(root)
    staged, model = statcan_transformers(releases)
    folder = run_build(
        staged,
        model,
        latest_releases(releases),
        BUILD_ID,
        data_root=root,
        database_file_name=RESEARCH_DATABASE_FILE_NAME,
    )
    return duckdb.connect(str(folder / RESEARCH_DATABASE_FILE_NAME), read_only=True)


# --- Downloading ----------------------------------------------------------------


def test_research_extract_downloads_both_tables_into_the_research_folder(tmp_path):
    def answer(request):
        path = request.url.path
        if path.endswith("/getCubeMetadata"):
            details = {
                "cubeTitleEn": "t", "cubeTitleFr": "t", "releaseTime": "2026-12-08T08:30",
                "cubeStartDate": "1997-01-01", "cubeEndDate": "2026-10-01",
            }  # fmt: skip
            return httpx.Response(200, json=[{"status": "SUCCESS", "object": details}])
        if "/getFullTableDownloadCSV/" in path:
            product_id = path.split("/")[-2]
            url = f"https://www150.statcan.gc.ca/n1/tbl/csv/{product_id}-eng.zip"
            return httpx.Response(200, json={"status": "SUCCESS", "object": url})
        return httpx.Response(200, content=ZIP_SIGNATURE + b"zip")

    assert STATCAN_RESEARCH_SOURCE in RESEARCH_SOURCES
    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        results = _run_source(client, STATCAN_RESEARCH_SOURCE, tmp_path, "run")

    assert [result.status for result in results] == ["downloaded", "downloaded"]
    for table in RESEARCH_STATCAN_TABLES:
        folder = raw_table_folder(statcan.SOURCE_NAME, table.product_id, tmp_path)
        files = sorted(p.name for p in (folder / "release=2026-12-08").iterdir())
        assert files == [f"{table.product_id}-eng.zip", MANIFEST_FILE_NAME, "metadata.json"]


# --- Building -------------------------------------------------------------------


def test_partner_trade_is_tidied_into_dollars_and_named_flows(tmp_path):
    write_release(tmp_path, TRADE, TRADE_HEADER, TRADE_ROWS)
    write_release(tmp_path, SERVICES, SERVICES_HEADER, SERVICES_ROWS)
    db = build(tmp_path)

    rows = db.sql(
        "SELECT month, flow, basis, seasonal_adjustment, value, revision_status, source_id "
        "FROM partner_trade_monthly ORDER BY month, flow, basis"
    ).fetchall()
    assert rows == [
        (date(1997, 1, 1), "balance", "balance_of_payments", "seasonally_adjusted",
         3_000_100_000, None, "statcan-12100011"),
        (date(1997, 1, 1), "export", "balance_of_payments", "seasonally_adjusted",
         16_000_200_000, None, "statcan-12100011"),
        (date(1997, 1, 1), "import", "balance_of_payments", "seasonally_adjusted",
         13_000_100_000, None, "statcan-12100011"),
        (date(1997, 1, 1), "import", "customs", "unadjusted",
         13_615_300_000, None, "statcan-12100011"),
        (date(2026, 10, 1), "export", "balance_of_payments", "seasonally_adjusted",
         40_000_000_000, "preliminary", "statcan-12100011"),
    ]  # fmt: skip


def test_services_labels_split_into_category_and_flow(tmp_path):
    write_release(tmp_path, SERVICES, SERVICES_HEADER, SERVICES_ROWS)
    db = build(tmp_path)

    rows = db.sql(
        "SELECT year, country, category, flow, value, status FROM services_trade_annual "
        "ORDER BY year, country, category"
    ).fetchall()
    assert rows == [
        (1990, "All countries", "Services", "export", 22_198_000_000, None),
        (1990, "United States", "Travel", "import", 5_000_000_000, None),
        (2024, "Bermuda", "Government services", "export", None, "x"),
        (2024, "United States", "Services", "balance", -1_200_000_000, None),
    ]


def test_a_table_not_downloaded_is_left_out(tmp_path):
    write_release(tmp_path, SERVICES, SERVICES_HEADER, SERVICES_ROWS)
    db = build(tmp_path)
    tables = {row[0] for row in db.sql("SHOW TABLES").fetchall()}
    assert "services_trade_annual" in tables
    assert "partner_trade_monthly" not in tables


def test_the_model_reads_only_the_newest_release(tmp_path):
    write_release(tmp_path, SERVICES, SERVICES_HEADER, SERVICES_ROWS[:1], date(2025, 11, 13))
    newer = [services_row("1990", "Services, exports", "All countries", "22200", "v10")]
    write_release(tmp_path, SERVICES, SERVICES_HEADER, newer)
    db = build(tmp_path)
    assert db.sql("SELECT release, value FROM services_trade_annual").fetchall() == [
        (RELEASE, 22_200_000_000)
    ]


def test_a_balance_that_does_not_add_up_stops_the_build(tmp_path):
    rows = [*TRADE_ROWS[:3], trade_row("1997-01", "Trade Balance", *BOP_SA, "United States",
                                       "3500.0", "v4")]  # fmt: skip
    write_release(tmp_path, TRADE, TRADE_HEADER, rows)
    with pytest.raises(BuildError, match="partner_trade_monthly"):
        build(tmp_path)


def test_a_missing_value_without_a_reason_stops_the_build(tmp_path):
    rows = [services_row("2024", "Travel, exports", "Bermuda", "", "v13")]
    write_release(tmp_path, SERVICES, SERVICES_HEADER, rows)
    with pytest.raises(BuildError, match="services_trade_annual"):
        build(tmp_path)


def test_an_unknown_flow_label_stops_the_build(tmp_path):
    rows = [services_row("2024", "Travel, re-exports", "Bermuda", "5", "v13")]
    write_release(tmp_path, SERVICES, SERVICES_HEADER, rows)
    with pytest.raises(BuildError, match="services_trade_annual"):
        build(tmp_path)


def test_a_changed_column_stops_the_build(tmp_path):
    header = [*TRADE_HEADER]
    header[6] = "Trading partners"
    write_release(tmp_path, TRADE, header, TRADE_ROWS)
    with pytest.raises(BuildError, match="source of trade_by_partner_monthly changed"):
        build(tmp_path)


def test_the_tables_are_traced_on_the_research_lineage_page(tmp_path):
    write_release(tmp_path, TRADE, TRADE_HEADER, TRADE_ROWS)
    write_release(tmp_path, SERVICES, SERVICES_HEADER, SERVICES_ROWS)
    build(tmp_path).close()

    lineage = read_lineage(BUILD_ID, tmp_path, research=True)
    edges = set(lineage.edges)
    assert ("raw--trade_by_partner_monthly", "staged--trade_by_partner_monthly") in edges
    assert ("staged--trade_by_partner_monthly", "model--partner_trade_monthly") in edges
    assert ("staged--services_trade_by_country_annual", "model--services_trade_annual") in edges
    manifest = json.loads(
        (serving_build_folder(BUILD_ID, tmp_path) / "build_manifest.json").read_text()
    )
    sources = {source["source_id"]: source["release"] for source in manifest["sources"]}
    assert sources == {"statcan-12100011": "2026-12-08", "statcan-36100007": "2026-12-08"}
