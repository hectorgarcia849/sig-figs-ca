"""Tests for the research build: CIMT downloads, staged and model datasets, and the whole build.

Everything runs offline on made-up CIMT zips: two years (2012 and 2013) of
imports and domestic exports, a handful of rows each, laid out like the real
files (a bilingual CSV header, fixed-width Windows-1252 name files).
"""

import hashlib
import io
import json
import zipfile
from datetime import date

import duckdb
import httpx
import pytest

from public_spend_tracker_pipeline.build.research import (
    research_model_transformers,
    research_staged_transformers,
)
from public_spend_tracker_pipeline.build.run import run_build
from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    RESEARCH_DATABASE_FILE_NAME,
    raw_release_folder,
    serving_build_folder,
)
from public_spend_tracker_pipeline.common.settings import (
    CIMT_FLOWS,
    DOMESTIC_EXPORTS,
    IMPORTS,
    cimt_file,
)
from public_spend_tracker_pipeline.extract.cimt import extract_cimt_file
from public_spend_tracker_pipeline.extract.files import ZIP_SIGNATURE
from public_spend_tracker_pipeline.release.lineage import read_lineage
from public_spend_tracker_pipeline.transform.staged_cimt import (
    TRADE_HEADER,
    SourceChangedError,
    StagedCimtNames,
    StagedCimtTrade,
)

FLOWS = {flow.flow: flow for flow in CIMT_FLOWS}
IMP_2012, IMP_2013 = cimt_file(FLOWS[IMPORTS], 2012), cimt_file(FLOWS[IMPORTS], 2013)
EXP_2012, EXP_2013 = (
    cimt_file(FLOWS[DOMESTIC_EXPORTS], 2012),
    cimt_file(FLOWS[DOMESTIC_EXPORTS], 2013),
)
RELEASE = date(2026, 11, 28)
BUILD_ID = "20261128-120000"
LAST_MODIFIED = "Wed, 04 Nov 2026 13:30:56 GMT"


# --- Made-up files ------------------------------------------------------------


def trade_csv(digits, rows):
    """A trade file: the bilingual header, then quoted rows like Statistics Canada's."""
    lines = [TRADE_HEADER.format(digits=digits)]
    for ym, code, country, province, state, value, quantity, unit in rows:
        state_text = f'"{state}"' if state else ""
        lines.append(
            f'"{ym}","{code}","{country}","{province}",{state_text},{value},{quantity},"{unit}"'
        )
    return ("\n".join(lines) + "\n").encode("utf-8")


def name_line(code, first, last, unit, name_en, name_fr):
    """One fixed-width line of a name file, in Windows-1252."""
    text = f"{code:<10} {first} {last} {unit:<3} {name_en:<80}{name_fr:<80}  ODPFN023_1  202609"
    return text.encode("cp1252") + b"\r\n"


# Codes: 7208510000 (steel plate) is renamed in 2013; 4407100000 (lumber) ends in
# 2012 and 4407110000 takes over in 2013 (a code revision).
IMPORT_NAMES = {
    "ODPF_1_HS10Desc.TXT": [
        ("7208510000", "201201", "201212", "KGM", "Steel plate, old name", "Tôle d'acier"),
        ("7208510000", "201301", "999912", "KGM", "Steel plate", "Tôle d'acier"),
        ("4407100000", "201201", "201212", "MTQ", "Lumber, coniferous", "Bois"),
        ("4407110000", "201301", "999912", "MTQ", "Lumber, of pine", "Bois de pin"),
    ],
    "ODPF_3_HS6MDesc.TXT": [
        ("720851", "201201", "999912", "KGM", "Flat-rolled iron, > 10 mm", "Laminés"),
        ("440710", "201201", "201212", "MTQ", "Lumber, coniferous", "Bois"),
        ("440711", "201301", "999912", "MTQ", "Lumber, of pine", "Bois de pin"),
    ],
}
EXPORT_NAMES = {
    "ODPF_2_HS8Desc.TXT": [
        ("72085100", "201201", "999912", "KGM", "Steel plate", "Tôle"),
        ("44071000", "201201", "201212", "MTQ", "Lumber, coniferous", "Bois"),
        ("44071100", "201301", "999912", "MTQ", "Lumber, of pine", "Bois de pin"),
    ],
    "ODPF_4_HS6XDesc.TXT": [
        ("720851", "201201", "999912", "KGM", "Flat-rolled iron, > 10 mm", "Laminés"),
        ("440710", "201201", "201212", "MTQ", "Lumber, coniferous", "Bois"),
        ("440711", "201301", "999912", "MTQ", "Lumber, of pine", "Bois de pin"),
    ],
}


def months(year, code, value, country="US", province="ON", state="MI", unit="KGM"):
    return [
        (f"{year}{month:02d}", code, country, province, state if country == "US" else None,
         value, 10, unit)
        for month in range(1, 13)
    ]  # fmt: skip


IMPORT_ROWS = {
    2012: months(2012, "7208510000", 100) + months(2012, "4407100000", 50, unit="MTQ"),
    2013: months(2013, "7208510000", 120)
    + months(2013, "4407110000", 60, unit="MTQ")
    + months(2013, "7208510000", 5, country="CN", province="BC"),
}
EXPORT_ROWS = {
    2012: months(2012, "72085100", 200) + months(2012, "44071000", 300, unit="MTQ"),
    2013: months(2013, "72085100", 220) + months(2013, "44071100", 330, unit="MTQ"),
}


def make_zip(flow, year, rows, names, folder=None):
    """A CIMT zip as bytes. Since 2020 the files sit in a folder inside the zip."""
    prefix = f"{folder}/" if folder else ""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            f"{prefix}{flow.trade_file}_{year}12C.csv", trade_csv(flow.code_digits, rows)
        )
        for file_name, lines in names.items():
            archive.writestr(prefix + file_name, b"".join(name_line(*line) for line in lines))
    return buffer.getvalue()


def store_release(root, source_file, content, release=RELEASE):
    """Put a made-up download in place, as the extractor would."""
    folder = raw_release_folder(source_file.source, source_file.name, release, root)
    folder.mkdir(parents=True)
    file_name = source_file.url.rsplit("/", 1)[-1]
    (folder / file_name).write_bytes(content)
    manifest = {
        "release": release.isoformat(),
        "server_last_modified": LAST_MODIFIED,
        "fetched_at": f"{release}T12:00:00+00:00",
        "files": [{"name": file_name, "language": "en,fr", "url": source_file.url,
                   "sha256": hashlib.sha256(content).hexdigest(), "size_bytes": len(content)}],
    }  # fmt: skip
    (folder / MANIFEST_FILE_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def made_up_releases(root):
    """Both flows, both years, one release each; 2013's zips use a folder inside."""
    releases = {}
    for source_file, flow, year, rows, names in [
        (IMP_2012, FLOWS[IMPORTS], 2012, IMPORT_ROWS[2012], IMPORT_NAMES),
        (IMP_2013, FLOWS[IMPORTS], 2013, IMPORT_ROWS[2013], IMPORT_NAMES),
        (EXP_2012, FLOWS[DOMESTIC_EXPORTS], 2012, EXPORT_ROWS[2012], EXPORT_NAMES),
        (EXP_2013, FLOWS[DOMESTIC_EXPORTS], 2013, EXPORT_ROWS[2013], EXPORT_NAMES),
    ]:
        folder_inside = f"CIMT-CICM_{flow.file_part}_{year}" if year == 2013 else None
        content = make_zip(flow, year, rows, names, folder_inside)
        releases[source_file] = [store_release(root, source_file, content)]
    return releases


# --- Downloads ----------------------------------------------------------------


class FakeStatCan:
    """Stands in for Statistics Canada's file server, and records each request."""

    def __init__(self, content=None, missing=False, last_modified=LAST_MODIFIED):
        self.content = content or ZIP_SIGNATURE + b"made-up zip"
        self.missing = missing
        self.last_modified = last_modified
        self.requests: list[str] = []

    def client(self):
        def handle(request):
            self.requests.append(request.method)
            if self.missing:
                return httpx.Response(404)
            headers = {"Last-Modified": self.last_modified,
                       "Content-Length": str(len(self.content))}  # fmt: skip
            body = b"" if request.method == "HEAD" else self.content
            return httpx.Response(200, headers=headers, content=body)

        return httpx.Client(transport=httpx.MockTransport(handle))


def test_a_new_file_is_downloaded(tmp_path):
    server = FakeStatCan()
    result = extract_cimt_file(server.client(), IMP_2012, tmp_path, today=RELEASE)
    assert result.status == "downloaded"
    assert server.requests == ["HEAD", "GET"]
    assert raw_release_folder(IMP_2012.source, IMP_2012.name, RELEASE, tmp_path).is_dir()


def test_an_unchanged_file_is_not_downloaded_again(tmp_path):
    server = FakeStatCan()
    store_release(tmp_path, IMP_2012, server.content, date(2026, 11, 1))
    result = extract_cimt_file(server.client(), IMP_2012, tmp_path, today=RELEASE)
    assert result.status == "already_current"
    assert server.requests == ["HEAD"]


def test_a_file_with_a_new_date_is_downloaded_and_compared(tmp_path):
    server = FakeStatCan(last_modified="Fri, 04 Dec 2026 13:30:00 GMT")
    store_release(tmp_path, IMP_2012, server.content, date(2026, 11, 1))
    result = extract_cimt_file(server.client(), IMP_2012, tmp_path, today=RELEASE)
    # Downloaded, but the same contents: nothing new is stored.
    assert server.requests == ["HEAD", "GET"]
    assert result.status == "already_current"


def test_this_years_file_may_not_be_published_yet(tmp_path):
    server = FakeStatCan(missing=True)
    this_year = cimt_file(FLOWS[IMPORTS], 2027)
    result = extract_cimt_file(server.client(), this_year, tmp_path, this_year=2027)
    assert result.status == "already_current"
    assert result.message == "not published yet"
    past = extract_cimt_file(server.client(), IMP_2012, tmp_path, this_year=2027)
    assert past.status == "failed"


# --- Staged datasets ------------------------------------------------------------


def staged_table(transformer):
    db = duckdb.connect()
    transformer.transform(db).create(transformer.name)
    return db


def test_trade_rows_are_read_and_typed(tmp_path):
    releases = made_up_releases(tmp_path)
    for source_file in (IMP_2012, IMP_2013):  # files at the top, and in a folder
        transformer = StagedCimtTrade(source_file, releases[source_file][0])
        db = staged_table(transformer)
        assert all(check.passed for check in transformer.checks(db))
    row = db.sql(f"SELECT * FROM {transformer.name} WHERE country = 'CN' LIMIT 1").fetchall()[0]
    assert row == (2013, 1, "7208510000", "CN", "BC", None, 5, 10, "KGM")


def test_a_changed_trade_header_stops_the_build(tmp_path):
    flow = FLOWS[IMPORTS]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        csv_text = trade_csv(10, IMPORT_ROWS[2012]).replace(b"Country/Pays", b"Partner/Partenaire")
        archive.writestr(f"{flow.trade_file}_201212C.csv", csv_text)
    folder = store_release(tmp_path, IMP_2012, buffer.getvalue())
    with pytest.raises(SourceChangedError, match="the columns changed"):
        staged_table(StagedCimtTrade(IMP_2012, folder))


def test_names_are_read_from_fixed_width_windows_1252(tmp_path):
    releases = made_up_releases(tmp_path)
    transformer = StagedCimtNames(IMP_2013, releases[IMP_2013][0])
    assert transformer.name == "cimt_imports_names"
    assert transformer.source == "cimt_imports_2013"
    db = staged_table(transformer)
    assert all(check.passed for check in transformer.checks(db))
    rows = db.sql(
        "SELECT code_digits, first_month, last_month, name_en, name_fr FROM cimt_imports_names "
        "WHERE code = '7208510000' ORDER BY first_month"
    ).fetchall()
    assert rows == [
        (10, date(2012, 1, 1), date(2012, 12, 1), "Steel plate, old name", "Tôle d'acier"),
        (10, date(2013, 1, 1), None, "Steel plate", "Tôle d'acier"),
    ]


def test_overlapping_names_fail_a_check(tmp_path):
    names = {**IMPORT_NAMES}
    names["ODPF_1_HS10Desc.TXT"] = [
        *IMPORT_NAMES["ODPF_1_HS10Desc.TXT"],
        ("4407110000", "201306", "999912", "MTQ", "Lumber, pine, again", "Bois"),
    ]
    folder = store_release(tmp_path, IMP_2013, make_zip(FLOWS[IMPORTS], 2013, [], names))
    transformer = StagedCimtNames(IMP_2013, folder)
    db = staged_table(transformer)
    failed = [check.name for check in transformer.checks(db) if not check.passed]
    assert failed == ["cimt_imports_names: a code has one name at a time"]


# --- The whole research build ---------------------------------------------------


@pytest.fixture
def research_build(tmp_path):
    """A complete research build of the made-up files, and its database."""
    releases = made_up_releases(tmp_path)
    folder = run_build(
        research_staged_transformers(releases),
        research_model_transformers(releases),
        [(source_file, folders[-1]) for source_file, folders in releases.items()],
        BUILD_ID,
        data_root=tmp_path,
        database_file_name=RESEARCH_DATABASE_FILE_NAME,
        work_on_disk=True,
    )
    db = duckdb.connect(str(folder / RESEARCH_DATABASE_FILE_NAME), read_only=True)
    yield tmp_path, db
    db.close()


def test_trade_by_month_has_every_row_of_every_year(research_build):
    _, db = research_build
    assert db.sql("SELECT count(*) FROM imports_monthly").fetchall()[0][0] == 24 + 36
    assert db.sql("SELECT count(*) FROM domestic_exports_monthly").fetchall()[0][0] == 48
    columns = [row[0] for row in db.sql("DESCRIBE imports_monthly").fetchall()]
    assert columns[:3] == ["year", "month", "hs10"]


def test_code_lists_use_the_names_of_each_month(research_build):
    _, db = research_build
    rows = db.sql(
        "SELECT year, hs6, hs6_name, hs8, hs10_name FROM import_codes_monthly "
        "WHERE hs10 = '7208510000' AND month = 1 ORDER BY year"
    ).fetchall()
    assert rows == [
        (2012, "720851", "Flat-rolled iron, > 10 mm", "72085100", "Steel plate, old name"),
        (2013, "720851", "Flat-rolled iron, > 10 mm", "72085100", "Steel plate"),
    ]
    # The lumber code that ended in 2012 is not listed in 2013.
    lumber = db.sql(
        "SELECT DISTINCT year, hs10 FROM import_codes_monthly WHERE hs6 LIKE '4407%' ORDER BY 1"
    ).fetchall()
    assert lumber == [(2012, "4407100000"), (2013, "4407110000")]
    exports = [row[0] for row in db.sql("DESCRIBE domestic_export_codes_monthly").fetchall()]
    assert exports == ["year", "month", "hs6", "hs6_name", "hs8", "hs8_name"]


def test_code_continuity_shows_the_lumber_code_break(research_build):
    _, db = research_build
    rows = dict(
        db.sql(
            "SELECT product_group, pct_kept FROM code_continuity WHERE flow = 'imports' "
            "AND code_digits = 6 AND year = 2013 AND comparison = 'previous_year'"
        ).fetchall()
    )
    # 2013 imports: steel (120 + 5) * 12 = 1,500 in a code of 2012; lumber 60 * 12 = 720
    # in a new code.
    assert rows == {"all": round(100 * 1500 / 2220, 1), "steel_aluminum": 100.0, "wood": 0.0}


def test_the_research_build_is_traced_on_its_lineage_page(research_build):
    root, _ = research_build
    lineage = read_lineage(BUILD_ID, root, research=True)
    edges = set(lineage.edges)
    assert ("raw--cimt_imports_2013", "staged--cimt_imports_names") in edges
    assert ("staged--cimt_imports_2012", "model--imports_monthly") in edges
    assert ("model--imports_monthly", "model--code_continuity") in edges
    assert "export" not in lineage.nodes
    assert lineage.nodes["serving"].name == RESEARCH_DATABASE_FILE_NAME
    assert not lineage.approved and lineage.research
    staged_names = lineage.nodes["staged--cimt_imports_names"]
    assert ("Read from the download", "cimt_imports_2013") in staged_names.facts
    manifest = json.loads(
        (serving_build_folder(BUILD_ID, root) / "build_manifest.json").read_text()
    )
    names = [d for d in manifest["datasets"] if d["name"] == "cimt_imports_names"]
    assert names[0]["source"] == "cimt_imports_2013"
