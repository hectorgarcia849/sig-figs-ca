"""USITC's annual tariff database: the base tariff rates the Chapter 99 duties come on top of.

    staged  tariff_database_<year>     one year's file, every version of every
                                       8-digit line, cleaned (one per release)
    model   tariff_base_rates          every year's lines from its newest release:
                                       the normal (MFN) and USMCA rates and the
                                       dates each version applied
            tariff_database_citations  one row per year: when the file was
                                       downloaded, USITC's date on it, and the
                                       citation USITC asks for

The files changed layout over the years, which the staged step evens out:
2012-2016 are separated by "|", later years by commas; 2025 and 2026 are in
Windows-1252 rather than UTF-8; dates are written "07/01/2020",
"1/1/2017 0:00:00" or "10/31/2012 00:00:00"; USMCA columns start in 2020
(before, Canada's preference is the NAFTA_CANADA_IND flag); and a rate given
only in words (most Chapter 99 lines) has 9999.999999 as its number, which
is kept as empty (the words are in the *_text_rate column).

The numbers in the files are not always exact: in 2016-2020 and 2022-2023
most ad valorem rates are cut to two decimals (3.4% stored as 0.03; in 2016
even the Excel copy has it so). The rate's text ("3.4%", "Free") is the
legal wording and is right in every year, so mfn_ad_valorem_pct is read from
it for simple percentage rates and "Free" (empty for specific and compound
rates such as "1.9 cents/kg" or "5.8% + 2.2 cents/kg", where the text and the
*_rate numbers must be used).
"""

from __future__ import annotations

import csv
import io
import json
import tempfile
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path

import duckdb

from public_spend_tracker_pipeline.common.paths import MANIFEST_FILE_NAME, MODEL, STAGED
from public_spend_tracker_pipeline.common.settings import USITC_TARIFF_DATABASE_SOURCE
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
from public_spend_tracker_pipeline.transform.staged_cimt import SourceChangedError

TEXT_COLUMNS = (
    "brief_description",
    "quantity_1_code",
    "quantity_2_code",
    "mfn_text_rate",
    "mfn_rate_type_code",
    "col1_special_text",
    "nafta_canada_ind",
    "usmca_indicator",
    "usmca_rate_type_code",
    "col2_text_rate",
    "additional_duty",
    "footnote_comment",
)
NUMBER_COLUMNS = (
    "mfn_ad_val_rate",
    "mfn_specific_rate",
    "mfn_other_rate",
    "usmca_ad_val_rate",
    "usmca_specific_rate",
    "usmca_other_rate",
)
DATE_COLUMNS = ("begin_effect_date", "end_effective_date")
COLUMNS = ("hts8", *TEXT_COLUMNS, *NUMBER_COLUMNS, *DATE_COLUMNS)
# A rate written only in words has this number in the file.
WORDS_ONLY = 9999.0
# Every file has these columns (USMCA ones may be missing before 2020).
REQUIRED = ("hts8", "brief_description", "mfn_text_rate", "mfn_ad_val_rate", *DATE_COLUMNS)


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252")


def _date(text: str) -> str:
    """A file's date ("07/01/2020", "1/1/2017 0:00:00") as YYYY-MM-DD; "" if empty."""
    text = text.strip()
    if not text:
        return ""
    return datetime.strptime(text.split()[0], "%m/%d/%Y").date().isoformat()


def _number(text: str) -> str:
    """A rate's number as text, or "" when empty or written only in words (9999.999999)."""
    text = text.strip()
    if not text:
        return ""
    value = float(text)
    return "" if value >= WORDS_ONLY else repr(value)


def read_tariff_file(content: bytes, label: str) -> list[list[str]]:
    """One year's file as rows of COLUMNS, whatever its separator and encoding."""
    text = _decode(content)
    header = text.split("\n", 1)[0]
    separator = "|" if header.count("|") > header.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=separator)
    names = [name.strip().lower() for name in next(reader)]
    if missing := [column for column in REQUIRED if column not in names]:
        raise SourceChangedError(f"{label}: columns not found: {', '.join(missing)}")
    at = {name: i for i, name in enumerate(names)}
    rows = []
    for cells in reader:
        if not any(cell.strip() for cell in cells):
            continue
        cells = cells + [""] * (len(names) - len(cells))

        def cell(name: str, cells: list[str] = cells) -> str:
            return cells[at[name]].strip() if name in at else ""

        hts8 = "".join(ch for ch in cell("hts8") if ch.isdigit()).zfill(8)
        rows.append(
            [
                hts8,
                *(cell(c) for c in TEXT_COLUMNS),
                *(_number(cell(c)) for c in NUMBER_COLUMNS),
                *(_date(cell(c)) for c in DATE_COLUMNS),
            ]
        )
    return rows


class StagedTariffDatabase(Transformer):
    """One year's USITC tariff database file, cleaned: a row per version of each 8-digit line."""

    stage = STAGED

    def __init__(self, year: int, release_folder: Path) -> None:
        manifest = json.loads((release_folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
        self.year = year
        self.name = f"tariff_database_{year}"
        self.source = self.name
        self.description = f"USITC tariff database {year}: base rates of every 8-digit line"
        self.release = date.fromisoformat(manifest["release"])
        self.file = release_folder / manifest["files"][0]["name"]

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        rows = read_tariff_file(self.file.read_bytes(), f"{self.name} release {self.release}")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rows.csv"
            with open(path, "w", encoding="utf-8", newline="") as out:
                writer = csv.writer(out)
                writer.writerow(COLUMNS)
                writer.writerows(rows)
            db.sql(f"""CREATE OR REPLACE TEMP TABLE loaded_{self.name} AS
                       SELECT * FROM read_csv({sql_text(str(path))}, header = true,
                                              all_varchar = true)""")
        numbers = ", ".join(f"TRY_CAST(nullif({c}, '') AS DOUBLE) AS {c}" for c in NUMBER_COLUMNS)
        texts = ", ".join(f"nullif({c}, '') AS {c}" for c in TEXT_COLUMNS)
        dates = ", ".join(f"TRY_CAST(nullif({c}, '') AS DATE) AS {c}" for c in DATE_COLUMNS)
        # a version listed twice, word for word, is kept once
        return db.sql(f"""
            SELECT DISTINCT {self.year} AS year, hts8, {texts}, {numbers}, {dates},
                   CASE WHEN lower(trim(mfn_text_rate)) = 'free' THEN 0.0
                        WHEN regexp_full_match(trim(mfn_text_rate), '[0-9]+(\\.[0-9]+)?%')
                        THEN CAST(rtrim(trim(mfn_text_rate), '%') AS DOUBLE)
                   END AS mfn_ad_valorem_pct
            FROM loaded_{self.name}
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        name = self.name
        return [
            has_rows(db, name),
            no_missing_values(db, name, ["hts8", "begin_effect_date"]),
            expect_no_rows(
                db,
                f"{name}: every code has 8 digits",
                f"SELECT * FROM {name} WHERE NOT regexp_matches(hts8, '^\\d{{8}}$')",
            ),
            # Chapter 99 lines are left out: USITC's 2020 file has one (9903.88.48) that
            # ends before it starts, and they are not base rates.
            expect_no_rows(
                db,
                f"{name}: no version ends before it starts (chapters 1-97)",
                f"SELECT * FROM {name} WHERE end_effective_date < begin_effect_date "
                "AND NOT starts_with(hts8, '99')",
            ),
        ]


class TariffBaseRates(Transformer):
    """Every year's 8-digit lines with base rates and dates, from each year's newest release."""

    name = "tariff_base_rates"
    description = "Normal (MFN) and USMCA tariff rates by 8-digit HTS line and date, 2012 on"
    stage = MODEL
    reads = (USITC_TARIFF_DATABASE_SOURCE,)
    layout = Layout(
        keys=("year", "hts8", "begin_effect_date", "end_effective_date", "mfn_text_rate"),
        tracked=("mfn_ad_valorem_pct",)
        + tuple(
            c
            for c in COLUMNS
            if c not in ("hts8", "begin_effect_date", "end_effective_date", "mfn_text_rate")
        ),
        ignored=("accessed_on",),
    )

    def __init__(self, years: Sequence[int] = ()) -> None:
        self.years = tuple(years)
        self.inputs = tuple(f"tariff_database_{year}" for year in self.years)

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        parts = " UNION ALL ".join(
            f"SELECT * EXCLUDE (release), release AS accessed_on FROM tariff_database_{year} "
            f"WHERE release = (SELECT max(release) FROM tariff_database_{year})"
            for year in self.years
        )
        return db.sql(f"SELECT * FROM ({parts}) ORDER BY year, hts8, begin_effect_date")

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        return [has_rows(db, self.name), no_duplicate_keys(db, self.name, self.layout.keys)]


CITATION_COLUMNS = {
    "year": "INTEGER",
    "accessed_on": "DATE",
    "publisher_file_date": "DATE",
    "file_name": "VARCHAR",
    "sha256": "VARCHAR",
    "citation": "VARCHAR",
}


class TariffDatabaseCitations(Transformer):
    """One row per year: when the file used was downloaded, and the citation USITC asks for."""

    name = "tariff_database_citations"
    description = "How to cite each year's USITC tariff database file, with its download date"
    stage = MODEL
    reads = (USITC_TARIFF_DATABASE_SOURCE,)
    layout = Layout(
        keys=("year",),
        tracked=("accessed_on", "publisher_file_date", "file_name", "sha256", "citation"),
    )

    def __init__(self, newest_folders: Sequence[tuple[int, Path]] = ()) -> None:
        self.newest_folders = tuple(newest_folders)

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        rows = []
        for year, folder in self.newest_folders:
            manifest = json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
            downloaded = manifest["files"][0]
            rows.append(
                (
                    year,
                    date.fromisoformat(manifest["accessed_on"]),
                    date.fromisoformat(manifest["publisher_file_date"]),
                    downloaded["name"],
                    downloaded["sha256"],
                    manifest["citation"],
                )
            )
        columns = ", ".join(
            f"CAST({name} AS {kind}) AS {name}" for name, kind in CITATION_COLUMNS.items()
        )
        return db.sql(
            f"SELECT {columns} FROM ({sql_table(list(CITATION_COLUMNS), rows)}) ORDER BY year"
        )

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        return [has_rows(db, self.name), no_duplicate_keys(db, self.name, self.layout.keys)]
