"""Tests for the trade datasets of the research build: tariff schedule lists, CBP energy
lists, Federal Register documents and Canada Gazette instruments and schedules.

Everything runs offline on made-up downloads laid out like the extractors
store them. The tariff schedule's PDF text is put straight into the research
cache, so the tests need neither real PDFs nor macOS.
"""

import hashlib
import io
import json
import zipfile
from datetime import date

import duckdb

from public_spend_tracker_pipeline.build import research
from public_spend_tracker_pipeline.build.run import latest_releases, run_build
from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    RESEARCH_DATABASE_FILE_NAME,
    cache_file,
    raw_batch_folder,
    raw_release_folder,
)
from public_spend_tracker_pipeline.common.settings import CBP_ENERGY_LISTS, HTS_TEXT_CACHE
from public_spend_tracker_pipeline.extract import published
from public_spend_tracker_pipeline.extract.document_batches import DOCUMENTS_FILE_NAME
from public_spend_tracker_pipeline.release.lineage import read_lineage
from public_spend_tracker_pipeline.transform.hts_lists import read_lists
from public_spend_tracker_pipeline.transform.model_trade_documents import (
    contents_instruments,
    order_schedules,
    readable_title,
)
from public_spend_tracker_pipeline.transform.staged_trade import hts_codes_in_cell

# --- Pieces ----------------------------------------------------------------------

CHAPTER_99_TEXT = """<<<PAGE 1>>>
Harmonized Tariff Schedule of the United States Revision 23 (2026)
(m) The rates of duty set forth in heading 9903.81.90 apply to all imported derivative
iron or steel products that are classified in the following subheadings of the HTSUS:
7216.91.0010; 7301.20.10;
7302.30.00; 9903.81.90.
For subheadings 7317.00.55 and 7317.00.65, this provision shall apply to those numbers.
(b) The rate of duty set forth in these headings applies to articles of Canada as follows:
(1) Heading 9903.03.12 applies to articles classifiable in the following provisions:
0406.10.64
2203.00.00
0406.10.64
(2) Heading 9903.03.13 applies to articles classifiable in the following provisions:
0402.10.05
(3) Heading 9903.03.14 applies to articles classifiable in the following provisions:
0409.00.00
<<<PAGE 2>>>
Annotated for Statistical Reporting Purposes
0505.10.00
(c) As provided in heading 9903.03.15, the additional duties shall not apply to:
"""


def test_read_lists_finds_each_list_by_its_opening_sentence():
    found = {}
    for item in read_lists(CHAPTER_99_TEXT):
        found.setdefault(item.list_id, []).append(item.code)
    assert found["s232_steel_deriv_m"] == ["7216.91.0010", "7301.20.10", "7302.30.00"]
    assert found["s338_alcohol"] == ["0406.10.64", "2203.00.00"]  # a repeated code kept once
    assert found["s338_dairy"] == ["0402.10.05"]
    assert found["s338_motor_vehicles"] == ["0409.00.00", "0505.10.00"]  # across a page break


def test_cbp_cells_with_one_or_several_codes():
    assert hts_codes_in_cell("2504105000") == ["2504.10.5000"]
    assert hts_codes_in_cell("7208.39.0020 and 7208.39.0025") == ["7208.39.0020", "7208.39.0025"]
    assert hts_codes_in_cell("6815.11, 6815.12, and 6815.19") == ["6815.11", "6815.12", "6815.19"]
    assert hts_codes_in_cell("8112927000 and 8112992000") == ["8112.92.7000", "8112.99.2000"]


GAZETTE_CONTENTS = b"""<html><body><main><ul>
<li> <a href="sor-dors66-eng.html"> United States Surtax Order (2025-1) <br> Customs Tariff </a>
  <br> SOR/2025-66 <br> 03/03/25 <br> new</li>
<li> <a href="sor-dors67-eng.html"> Explosives Regulations, 2013 &mdash; Regulations Amending the
  <br/> Explosives Act </a> <br/> SOR/2025-67 <br/> 04/03/25 </li>
<li><a href="#top">Back to top</a></li>
</ul><aside><ul><li><a href="x-eng.html">Aside <br> Act</a> <br> SOR/2025-99</li></ul>
</aside>
</main></body></html>"""

ISSUE_URL = "https://gazette.gc.ca/rp-pr/p2/2025/2025-03-12/html/index-eng.html"


def test_contents_instruments_reads_title_act_number_and_date():
    found = contents_instruments(GAZETTE_CONTENTS, ISSUE_URL)
    assert [f["registration_number"] for f in found] == ["SOR/2025-66", "SOR/2025-67"]
    first, second = found
    assert first["act"] == "Customs Tariff"
    assert first["registered_on"] == date(2025, 3, 3)
    assert first["page_url"].endswith("/2025-03-12/html/sor-dors66-eng.html")
    assert second["title"] == "Regulations Amending the Explosives Regulations, 2013"
    assert readable_title("Plain title") == "Plain title"


SURTAX_ORDER = b"""<html><body><p>SOR/2025-66 United States Surtax Order (2025-1)</p>
<p>SCHEDULE 1 (Subsection 3(1) and paragraph 3(2)(b))</p><p>Goods Subject to Surtax</p>
<p>0105.11.22 0105.94.92 0105.94.92</p>
<p>SCHEDULE 2 (Paragraph 3(2)(b))</p><p>Tariff Items &mdash; Chapters 98 and 99</p><p>9804.30.00</p>
<p>REGULATORY IMPACT ANALYSIS STATEMENT</p><p>Also mentions 7208.10.00.</p></body></html>"""


def test_order_schedules_reads_each_schedule_and_stops_at_the_explanation():
    schedules = order_schedules(SURTAX_ORDER)
    assert [(number, items) for number, _, items in schedules] == [
        ("1", ["0105.11.22", "0105.94.92", "0105.94.92"]),
        ("2", ["9804.30.00"]),
    ]


# --- A whole (trade-only) build -------------------------------------------------------


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def make_hts_release(root, day, name, text):
    """A tariff schedule release folder, with its text already in the cache."""
    folder = raw_release_folder("usitc_hts", "chapter_99", day, root)
    folder.mkdir(parents=True)
    pdf = b"%PDF-1.6 " + name.encode()
    (folder / "chapter_99.pdf").write_bytes(pdf)
    sha = hashlib.sha256(pdf).hexdigest()
    write_json(
        folder / MANIFEST_FILE_NAME,
        {
            "release": day.isoformat(),
            "fetched_at": "2026-11-29T00:00:00+00:00",
            "hts_release": name,
            "files": [{"name": "chapter_99.pdf", "language": "en", "sha256": sha}],
        },
    )
    cached = cache_file(HTS_TEXT_CACHE, sha, ".txt", root)
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(text, encoding="utf-8")


def make_cbp_list(root, source_file, day, rows):
    """A CBP energy list as a tiny .xlsx: a title row, a header row, then the rows."""
    folder = raw_release_folder(source_file.source, source_file.name, day, root)
    folder.mkdir(parents=True)
    texts = ["Energy list", "Commodity", "HTS Number", "HTS Description"]
    for commodity, number, description in rows:
        texts += [commodity, number, description]
    index = {text: i for i, text in enumerate(dict.fromkeys(texts))}

    def cell(ref, text):
        return f'<c r="{ref}" t="s"><v>{index[text]}</v></c>'

    sheet_rows = [
        f'<row r="1">{cell("A1", "Energy list")}</row>',
        f'<row r="2">{cell("A2", "Commodity")}{cell("B2", "HTS Number")}'
        f"{cell('C2', 'HTS Description')}</row>",
    ]
    for n, (commodity, number, description) in enumerate(rows, start=3):
        sheet_rows.append(
            f'<row r="{n}">{cell(f"A{n}", commodity)}{cell(f"B{n}", number)}'
            f"{cell(f'C{n}', description)}</row>"
        )
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    shared = "".join(f"<si><t>{text}</t></si>" for text in index)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as xlsx:
        xlsx.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'
            '<sheet name="Commodities" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        xlsx.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.'
            'openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
            'Target="worksheets/sheet1.xml"/></Relationships>',
        )
        xlsx.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}">{shared}</sst>')
        xlsx.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{ns}"><sheetData>{"".join(sheet_rows)}</sheetData></worksheet>',
        )
    (folder / published.file_name(source_file)).write_bytes(buffer.getvalue())
    write_json(
        folder / MANIFEST_FILE_NAME,
        {
            "release": day.isoformat(),
            "fetched_at": "2026-11-29T00:00:00+00:00",
            "files": [{"name": published.file_name(source_file), "language": "en", "sha256": "x"}],
        },
    )


def make_batch(root, source, table, batch_id, lists, documents, manifest):
    folder = raw_batch_folder(source, table, batch_id, root)
    folder.mkdir(parents=True)
    for name, content in lists.items():
        (folder / name).write_bytes(content)
    with zipfile.ZipFile(folder / DOCUMENTS_FILE_NAME, "w") as zipped:
        for name, content in documents.items():
            zipped.writestr(name, content)
    write_json(
        folder / MANIFEST_FILE_NAME,
        {
            "batch": batch_id,
            "fetched_at": "2026-11-29T00:00:00+00:00",
            "documents_file": DOCUMENTS_FILE_NAME,
            **manifest,
        },
    )


def test_trade_build_makes_every_dataset(tmp_path):
    root = tmp_path / "research"
    make_hts_release(root, date(2026, 10, 30), "2026HTSRev22", CHAPTER_99_TEXT)
    make_hts_release(
        root,
        date(2026, 11, 10),
        "2026HTSRev23",
        CHAPTER_99_TEXT.replace("0402.10.05", "0402.10.05\n0402.21.05"),
    )
    make_cbp_list(
        root,
        CBP_ENERGY_LISTS[2],
        date(2026, 11, 29),
        [
            ("Uranium", "2612100000", "Uranium ores"),
            ("Graphite", "6815.11 and 6815.12", "Graphite articles"),
        ],
    )
    listing = [
        {
            "document_number": "2026-14997",
            "publication_date": "2026-07-23",
            "type": "Presidential Document",
            "title": "Motor vehicles",
            "agencies": [{"name": "Executive Office of the President"}],
            "citation": "91 FR 46663",
            "proclamation_number": 11048,
            "full_text_xml_url": "https://example/2026-14997.xml",
        }
    ]
    make_batch(
        root,
        "federal_register",
        "documents",
        "20261129-000000-001",
        {"listing-2026-07.json": json.dumps(listing).encode()},
        {"2026-07-23_2026-14997.xml": b"<?xml version='1.0'?><DOC/>"},
        {
            "listings": [{"month": "2026-07", "file": "listing-2026-07.json", "sha256": "x"}],
            "documents": [
                {
                    "document_number": "2026-14997",
                    "status": "saved",
                    "file": "2026-07-23_2026-14997.xml",
                }
            ],
        },
    )
    page_url = ISSUE_URL.replace("index-eng.html", "sor-dors66-eng.html")
    make_batch(
        root,
        "canada_gazette",
        "issues",
        "20261129-000000-001",
        {},
        {
            "p2/2025-03-12/index-eng.html": GAZETTE_CONTENTS,
            "p2/2025-03-12/sor-dors66-eng.html": SURTAX_ORDER,
            "p2/2025-03-12/sor-dors67-eng.html": b"<html>Explosives</html>",
        },
        {
            "indexes": [],
            "issues": [
                {
                    "part": 2,
                    "date": "2025-03-12",
                    "folder": "2025-03-12",
                    "url": ISSUE_URL,
                    "file": "p2/2025-03-12/index-eng.html",
                    "pages": [page_url],
                }
            ],
            "pages": [
                {"url": page_url, "status": "saved", "file": "p2/2025-03-12/sor-dors66-eng.html"},
                {
                    "url": page_url.replace("66", "67"),
                    "status": "saved",
                    "file": "p2/2025-03-12/sor-dors67-eng.html",
                },
            ],
        },
    )

    releases = research.find_trade_releases(root)
    batches = research.find_trade_batches(root)
    serving = run_build(
        research.trade_staged_transformers(releases, root),
        research.trade_model_transformers(releases, batches),
        [*latest_releases(releases), *latest_releases(batches)],
        "20261129-120000",
        data_root=root,
        database_file_name=RESEARCH_DATABASE_FILE_NAME,
    )

    db = duckdb.connect(str(serving / RESEARCH_DATABASE_FILE_NAME), read_only=True)
    dairy = db.sql(
        "SELECT release, code FROM hts_list_codes WHERE list_id = 's338_dairy' "
        "ORDER BY release, code"
    ).fetchall()
    assert dairy == [
        (date(2026, 10, 30), "0402.10.05"),
        (date(2026, 11, 10), "0402.10.05"),
        (date(2026, 11, 10), "0402.21.05"),
    ]
    assert db.sql(
        "SELECT hts_code, commodity FROM cbp_energy_codes ORDER BY first_row, hts_code"
    ).fetchall() == [("2612.10.0000", "Uranium"), ("6815.11", "Graphite"), ("6815.12", "Graphite")]
    assert db.sql(
        "SELECT document_number, proclamation_number, xml_saved FROM federal_register_documents"
    ).fetchall() == [("2026-14997", "11048", True)]
    assert db.sql(
        "SELECT registration_number, act FROM gazette_instruments ORDER BY 1"
    ).fetchall() == [("SOR/2025-66", "Customs Tariff"), ("SOR/2025-67", "Explosives Act")]
    items = db.sql(
        "SELECT schedule, tariff_item FROM gazette_schedule_items ORDER BY schedule_index, position"
    ).fetchall()
    assert items == [("1", "0105.11.22"), ("1", "0105.94.92"), ("2", "9804.30.00")]
    db.close()

    # The lineage page finds every model's code, and links the batches each one reads itself.
    lineage = read_lineage("20261129-120000", root, research=True)
    assert not any("no longer in the code" in note for note in lineage.notes)
    for node in lineage.nodes.values():
        assert "This dataset is not in the current code." not in node.warnings
    assert {
        ("raw--documents", "model--federal_register_documents"),
        ("raw--issues", "model--gazette_instruments"),
        ("raw--issues", "model--gazette_schedule_items"),
    } <= lineage.dashed
    assert lineage.nodes["model--gazette_instruments"].warnings == [
        "Declares no inputs: it reads the issues downloads itself (dashed lines)."
    ]


def test_an_impossible_registration_date_is_left_empty():
    from public_spend_tracker_pipeline.transform.model_trade_documents import (
        DAY_MONTH_YEAR,
        registered_date,
    )

    assert registered_date(DAY_MONTH_YEAR.match("15/20/23")) is None
    assert str(registered_date(DAY_MONTH_YEAR.match("15/12/23"))) == "2023-12-15"
