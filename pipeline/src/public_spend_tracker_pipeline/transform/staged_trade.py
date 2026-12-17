"""Staged datasets from the trade downloads that come in releases.

    hts_chapter_99_lists        the product lists in each US tariff schedule
                                release's Chapter 99 (one dataset per release)
    cbp_energy_list_<date>      one of CBP's lists of Canadian energy products
                                at the 10% IEEPA rate (one dataset per list)

The Federal Register and the Canada Gazette arrive in batches rather than
releases, so they are read straight into model datasets instead
(transform/model_trade_documents.py).
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import duckdb

from public_spend_tracker_pipeline.common.paths import MANIFEST_FILE_NAME, MODEL, STAGED
from public_spend_tracker_pipeline.common.settings import CBP_SOURCE, PublishedFile
from public_spend_tracker_pipeline.extract import published
from public_spend_tracker_pipeline.transform.base import (
    CheckResult,
    Layout,
    Transformer,
    expect_no_rows,
    has_rows,
    no_duplicate_keys,
    no_missing_values,
    sql_table,
    sql_text,
)
from public_spend_tracker_pipeline.transform.hts_lists import read_lists
from public_spend_tracker_pipeline.transform.hts_text import cached_pdf_text
from public_spend_tracker_pipeline.transform.staged_cimt import SourceChangedError
from public_spend_tracker_pipeline.transform.xlsx import read_sheets

HTS_LISTS = "hts_chapter_99_lists"
HTS_LIST_COLUMNS = ("hts_release", "list_id", "heading", "code", "code_digits", "position")
# What a code in a list must look like: 7206, 7302.10, 7208.10.15 or 7216.91.0010.
CODE_PATTERN = r"^\d{4}(\.\d{2}(\.\d{2}(\d{2})?)?)?$"
CBP_COLUMNS = ("row_number", "commodity", "hts_number", "hts_code", "description")
CBP_HTS_HEADER = "HTS Number"


class StagedHtsChapter99Lists(Transformer):
    """The product lists in one tariff schedule release's Chapter 99, a row per code.

    release_folder  The release's download folder (extract/usitc_hts.py).
    root            The research folder, where the cache of PDF text lives.
    """

    name = HTS_LISTS
    stage = STAGED
    source = "chapter_99"
    description = "Products listed by each Chapter 99 tariff action, per tariff schedule release"

    def __init__(self, release_folder: Path, root: Path) -> None:
        manifest = json.loads((release_folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
        self.release = date.fromisoformat(manifest["release"])
        self.hts_release = manifest["hts_release"]
        downloaded = manifest["files"][0]
        self.pdf = release_folder / downloaded["name"]
        self.sha256 = downloaded["sha256"]
        self.root = root

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        """Read the PDF's text (from the cache when it is there) and every list in it."""
        listed = read_lists(cached_pdf_text(self.pdf, self.sha256, self.root))
        if not listed:  # releases before 2025 have none of these lists: an empty table
            return db.sql(
                "SELECT NULL::VARCHAR AS hts_release, NULL::VARCHAR AS list_id, "
                "NULL::VARCHAR AS heading, NULL::VARCHAR AS code, NULL::INTEGER AS code_digits, "
                "NULL::INTEGER AS position WHERE FALSE"
            )
        rows = [
            (
                self.hts_release,
                item.list_id,
                item.heading,
                item.code,
                len(item.code.replace(".", "")),
                item.position,
            )
            for item in listed
        ]
        return db.sql(f"""
            SELECT hts_release, list_id, heading, code,
                   CAST(code_digits AS INTEGER) AS code_digits,
                   CAST(position AS INTEGER) AS position
            FROM ({sql_table(HTS_LIST_COLUMNS, rows)})
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """Each code once per list, and every code shaped like a tariff code."""
        return [
            no_duplicate_keys(db, self.name, ["list_id", "code"]),
            expect_no_rows(
                db,
                f"{self.name}: every code is shaped like a tariff code",
                f"SELECT * FROM {self.name} WHERE NOT regexp_matches(code, '{CODE_PATTERN}')",
            ),
        ]


# A code written with its dots in a CBP cell: 6815.11, 7208.39.00 or 7208.39.0020.
DOTTED_CODE = re.compile(r"\b\d{4}\.\d{2}(?:\.\d{2}(?:\d{2})?)?\b")


def hts_codes_in_cell(cell: str) -> list[str]:
    """The codes in one CBP "HTS Number" cell, written the HTS way.

    Most cells hold one 10-digit number without dots ("2504105000" ->
    "2504.10.5000"); a few hold several written codes ("7208.39.0020 and
    7208.39.0025", "6815.11, 6815.12, 6815.13, and 6815.19"), one row each.
    """
    dotted = DOTTED_CODE.findall(cell)
    if dotted:
        return dotted
    codes = []
    for digits in re.findall(r"\d+", cell):  # "8112927000 and 8112992000": each number
        if len(digits) in (8, 10):
            codes.append(f"{digits[:4]}.{digits[4:6]}.{digits[6:]}")
        elif len(digits) == 6:
            codes.append(f"{digits[:4]}.{digits[4:6]}")
        else:
            codes.append(digits)  # an odd number: kept, and caught by the shape check
    return codes


class StagedCbpEnergyList(Transformer):
    """One of CBP's lists of Canadian energy products at the 10% IEEPA rate, a row per code.

    The lists are spreadsheets: a title row, a header row (with "HTS Number"),
    then one row per product, with the commodity group CBP put it in.
    """

    stage = STAGED

    def __init__(self, source_file: PublishedFile, release_folder: Path) -> None:
        self.source_file = source_file
        self.name = f"cbp_{source_file.name}"
        self.source = source_file.name
        self.description = f"CBP energy list: {source_file.purpose}"
        manifest = json.loads((release_folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
        self.release = date.fromisoformat(manifest["release"])
        self.xlsx = release_folder / published.file_name(source_file)

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        """Find the header row, then read every product row under it."""
        sheets = read_sheets(self.xlsx)
        rows = []
        for sheet_rows in sheets.values():
            header_at = next((i for i, row in enumerate(sheet_rows) if CBP_HTS_HEADER in row), None)
            if header_at is None:
                continue
            header = sheet_rows[header_at]
            hts, description = header.index(CBP_HTS_HEADER), header.index("HTS Description")
            commodity = next(i for i, name in enumerate(header) if "ommodity" in name)
            for number, row in enumerate(sheet_rows[header_at + 1 :], start=header_at + 2):
                cells = row + [""] * (len(header) - len(row))
                codes = hts_codes_in_cell(cells[hts])
                for code in codes:
                    row_values = (
                        number,
                        cells[commodity].strip(),
                        cells[hts].strip(),
                        code,
                        cells[description].strip(),
                    )
                    rows.append(row_values)
        if not rows:
            raise SourceChangedError(
                f"{self.name}: no '{CBP_HTS_HEADER}' column found in {self.xlsx}"
            )
        return db.sql(f"""
            SELECT CAST(row_number AS INTEGER) AS row_number, commodity, hts_number, hts_code,
                   description
            FROM ({sql_table(CBP_COLUMNS, rows)})
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """Rows found, each with a tariff code and a commodity."""
        return [
            has_rows(db, self.name),
            no_missing_values(db, self.name, ["hts_code", "commodity"]),
            expect_no_rows(
                db,
                f"{self.name}: every code is shaped like a tariff code",
                f"SELECT * FROM {self.name} WHERE NOT regexp_matches(hts_code, '{CODE_PATTERN}')",
            ),
        ]


# --- Model tables: every release's lists in one table ----------------------------


class HtsListCodes(Transformer):
    """Every Chapter 99 list's codes in every tariff schedule release, with the release's date."""

    name = "hts_list_codes"
    description = "Products listed by each Chapter 99 tariff action, in every release since 2018"
    stage = MODEL
    inputs = (HTS_LISTS,)
    layout = Layout(
        keys=("release", "list_id", "code"),
        tracked=("hts_release", "heading", "code_digits", "position"),
    )

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        return db.sql(f"""
            SELECT release, hts_release, list_id, heading, code, code_digits, position
            FROM {HTS_LISTS} ORDER BY release, list_id, position
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        return [has_rows(db, self.name), no_duplicate_keys(db, self.name, self.layout.keys)]


class CbpEnergyCodes(Transformer):
    """Every CBP energy list's codes, one row per list and code, with the list's commodity group."""

    name = "cbp_energy_codes"
    description = "Canadian energy products at the 10% IEEPA rate, per CBP list"
    stage = MODEL
    reads = (CBP_SOURCE,)
    layout = Layout(
        keys=("list_name", "hts_code"),
        tracked=("commodity", "hts_number", "description", "first_row"),
    )

    def __init__(self, list_names: Sequence[str] = ()) -> None:
        self.list_names = tuple(list_names)
        self.inputs = tuple(f"cbp_{name}" for name in self.list_names)

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        # each list's newest release; a code listed twice in one list keeps its first row
        parts = " UNION ALL ".join(
            f"""SELECT {sql_text(name)} AS list_name, * FROM cbp_{name}
                WHERE release = (SELECT max(release) FROM cbp_{name})"""
            for name in self.list_names
        )
        return db.sql(f"""
            SELECT list_name, hts_code,
                   arg_min(commodity, row_number) AS commodity,
                   arg_min(hts_number, row_number) AS hts_number,
                   arg_min(description, row_number) AS description,
                   min(row_number) AS first_row
            FROM ({parts}) GROUP BY list_name, hts_code ORDER BY list_name, first_row
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        return [has_rows(db, self.name), no_duplicate_keys(db, self.name, self.layout.keys)]
