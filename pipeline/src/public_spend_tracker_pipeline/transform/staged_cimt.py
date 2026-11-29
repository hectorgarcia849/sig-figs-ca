"""Turn one downloaded CIMT zip (Statistics Canada trade by HS code) into staged datasets.

Two kinds of staged dataset come from these zips (see settings, "Research data"):

    StagedCimtTrade   every row of one year's trade file, typed. One dataset
                      per zip, named after it: e.g. cimt_imports_2019.
    StagedCimtNames   the code names, with the months each name applied, read
                      from the newest year's zip (it carries the whole history).
                      One dataset per flow: cimt_imports_names,
                      cimt_domestic_exports_names.

Trade file (inside the zip, e.g. ODPFN014_201912C.csv), one row per month,
code, country, province and US state:

    year, month      2019, 1                     from "201901"
    code             "7208510000"                10 digits for imports, 8 for exports
    country          "US"                        Statistics Canada's two-letter code
    province         "ON"                        imports: where cleared; exports: of origin
    state            "MI"                        US rows only, otherwise empty
    value            123456                      Canadian dollars
    quantity, unit   789, "KGM"                  in the code's unit of measure

The header must be exactly as expected, or the step stops with
SourceChangedError rather than guess, as for every source.

Name files (e.g. ODPF_1_HS10Desc.TXT) are fixed-width text in Windows-1252,
one line per code and name, columns at fixed positions (checked on the 2012 to
2026 files):

    1-10 code | 12-17 first month YYYYMM | 19-24 last month YYYYMM (999912: still
    in use) | 26-28 unit | 30-109 English name | 110-189 French name

and become, one row per code and name:

    code_digits      6, 8 or 10
    code             "720851"
    first_month      DATE '2012-01-01'
    last_month       DATE '2021-12-01', or empty while still in use
    unit, name_en, name_fr
"""

from __future__ import annotations

import csv
import json
import re
import tempfile
import zipfile
from datetime import date
from pathlib import Path

import duckdb

from public_spend_tracker_pipeline.common.paths import MANIFEST_FILE_NAME, STAGED
from public_spend_tracker_pipeline.common.settings import (
    PublishedFile,
    cimt_flow_of,
)
from public_spend_tracker_pipeline.transform.base import (
    CheckResult,
    Transformer,
    expect_no_rows,
    has_rows,
    no_duplicate_keys,
    no_missing_values,
    sql_text,
)
from public_spend_tracker_pipeline.transform.staged_statcan import SourceChangedError

# The trade file's first line, with HS10 (imports) or HS8 (exports).
TRADE_HEADER = (
    "YearMonth/AnnéeMois,HS{digits},Country/Pays,Province,State/État,Value/Valeur,"
    "Quantity/Quantité,Unit of Measure/Unité de Mesure"
)
TRADE_COLUMNS = ["year_month", "code", "country", "province", "state", "value", "quantity", "unit"]
US = "US"

# Name files: where each field sits on a line (0-based, end not included).
NAME_FIELDS = {
    "code": (0, 10),
    "first_month": (11, 17),
    "last_month": (18, 24),
    "unit": (25, 28),
    "name_en": (29, 109),
    "name_fr": (109, 189),
}
STILL_IN_USE = "999912"
NAME_COLUMNS = ["code_digits", "code", "first_month", "last_month", "unit", "name_en", "name_fr"]


def _release_and_zip(source_file: PublishedFile, release_folder: Path) -> tuple[date, Path]:
    """The release a folder holds, from its manifest, and the zip inside it."""
    manifest = json.loads((release_folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
    return date.fromisoformat(manifest["release"]), release_folder / manifest["files"][0]["name"]


def _member(archive: zipfile.ZipFile, start: str, ending: str, label: str) -> str:
    """The one file in a zip whose name (without folder) starts and ends as given.

    The 2012-2019 zips hold their files at the top; later ones in a folder.
    """
    pattern = re.compile(rf"(^|/){re.escape(start)}[^/]*{re.escape(ending)}$", re.IGNORECASE)
    found = [name for name in archive.namelist() if pattern.search(name)]
    if len(found) != 1:
        raise SourceChangedError(
            f"{label}: expected one {start}...{ending} file in the zip, found "
            f"{found or 'none'}. It holds: {', '.join(archive.namelist())}"
        )
    return found[0]


class StagedCimtTrade(Transformer):
    """Every row of one year's CIMT trade file, typed and checked."""

    stage = STAGED

    def __init__(self, source_file: PublishedFile, release_folder: Path) -> None:
        self.source_file = source_file
        self.flow, self.year = cimt_flow_of(source_file)
        self.name = source_file.name
        self.description = source_file.purpose
        self.release, self.zip_file = _release_and_zip(source_file, release_folder)

    @property
    def label(self) -> str:
        return f"{self.name} release {self.release}"

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        """Unzip the trade file, check its header, and read it with our column names."""
        loaded = f"loaded_{self.name}"
        with tempfile.TemporaryDirectory() as temp_folder:
            with zipfile.ZipFile(self.zip_file) as archive:
                member = _member(archive, self.flow.trade_file, ".csv", self.label)
                csv_file = Path(archive.extract(member, temp_folder))
            self._check_header(csv_file)
            db.sql(f"""
                CREATE OR REPLACE TEMP TABLE {loaded} AS
                SELECT * FROM read_csv(
                    {sql_text(str(csv_file))},
                    header = true,
                    names = {TRADE_COLUMNS},
                    all_varchar = true
                )
            """)
        # The CSV file is deleted now; its rows are in DuckDB.
        return db.sql(f"""
            SELECT
                CAST(left(year_month, 4) AS INTEGER) AS year,
                CAST(right(year_month, 2) AS INTEGER) AS month,
                code, country, province, state,
                CAST(value AS BIGINT) AS value,
                CAST(quantity AS BIGINT) AS quantity,
                unit
            FROM {loaded}
        """)

    def _check_header(self, csv_file: Path) -> None:
        with open(csv_file, encoding="utf-8-sig", newline="") as file:
            header = file.readline().rstrip("\r\n")
        expected = TRADE_HEADER.format(digits=self.flow.code_digits)
        if header != expected:
            raise SourceChangedError(
                f"{self.label}: the columns changed.\n  Expected: {expected}\n  Found:    {header}"
            )

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """Rows are unique, of the file's year, with whole codes, sensible values and states."""
        name, digits = self.name, self.flow.code_digits
        return [
            has_rows(db, name),
            no_duplicate_keys(db, name, ["year", "month", "code", "country", "province", "state"]),
            no_missing_values(db, name, ["code", "country", "province", "unit"]),
            expect_no_rows(
                db,
                f"{name}: every row is in {self.year}, months 1 to 12",
                f"SELECT * FROM {name} WHERE year <> {self.year} OR month NOT BETWEEN 1 AND 12",
            ),
            expect_no_rows(
                db,
                f"{name}: every code has {digits} digits",
                f"SELECT * FROM {name} WHERE NOT regexp_full_match(code, '[0-9]{{{digits}}}')",
            ),
            expect_no_rows(
                db,
                f"{name}: no negative value or quantity",
                f"SELECT * FROM {name} WHERE value < 0 OR quantity < 0",
            ),
            expect_no_rows(
                db,
                f"{name}: a US state on every US row and on no other",
                f"SELECT * FROM {name} WHERE (country = '{US}') <> (state IS NOT NULL)",
            ),
        ]


class StagedCimtNames(Transformer):
    """The code names of one flow, with the months each applied, from one zip."""

    stage = STAGED

    def __init__(self, source_file: PublishedFile, release_folder: Path) -> None:
        self.flow, _ = cimt_flow_of(source_file)
        self.name = f"cimt_{self.flow.flow}_names"
        self.source = source_file.name
        self.description = (
            f"Names of the {self.flow.flow.replace('_', ' ')} codes, with the months each applied"
        )
        self.release, self.zip_file = _release_and_zip(source_file, release_folder)

    @property
    def label(self) -> str:
        return f"{self.name} from {self.source} release {self.release}"

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        """Read each name file, line by line, into one table."""
        loaded = f"loaded_{self.name}"
        with tempfile.TemporaryDirectory() as temp_folder:
            csv_file = Path(temp_folder) / "names.csv"
            with (
                zipfile.ZipFile(self.zip_file) as archive,
                open(csv_file, "w", encoding="utf-8", newline="") as out,
            ):
                writer = csv.writer(out)
                writer.writerow(NAME_COLUMNS)
                for digits, file_start in self.flow.name_files:
                    member = _member(archive, file_start, ".txt", self.label)
                    for line in archive.read(member).splitlines():
                        if line.strip():
                            writer.writerow([digits, *self._fields(line, member)])
            db.sql(f"""
                CREATE OR REPLACE TEMP TABLE {loaded} AS
                SELECT * FROM read_csv({sql_text(str(csv_file))}, header = true, all_varchar = true)
            """)
        return db.sql(f"""
            SELECT
                CAST(code_digits AS INTEGER) AS code_digits,
                code,
                strptime(first_month, '%Y%m')::DATE AS first_month,
                CASE WHEN last_month = '{STILL_IN_USE}' THEN NULL
                     ELSE strptime(last_month, '%Y%m')::DATE END AS last_month,
                nullif(unit, '') AS unit,
                name_en,
                nullif(name_fr, '') AS name_fr
            FROM {loaded}
        """)

    def _fields(self, line: bytes, member: str) -> list[str]:
        """One fixed-width line as its fields. Stops if the dates are not where expected."""
        text = _decode(line)
        fields = {name: text[start:end].strip() for name, (start, end) in NAME_FIELDS.items()}
        if not (fields["first_month"].isdigit() and fields["last_month"].isdigit()):
            raise SourceChangedError(
                f"{self.label}: {member} is not laid out as expected: {text[:40]!r}"
            )
        return [fields[name] for name in NAME_COLUMNS[1:]]

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """Codes have the right length, every name has an English text, and no spans overlap."""
        name = self.name
        return [
            has_rows(db, name),
            no_duplicate_keys(db, name, ["code_digits", "code", "first_month"]),
            no_missing_values(db, name, ["code", "name_en"]),
            expect_no_rows(
                db,
                f"{name}: every code has as many digits as its file says",
                f"SELECT * FROM {name} WHERE length(code) <> code_digits",
            ),
            expect_no_rows(
                db,
                f"{name}: no name ends before it starts",
                f"SELECT * FROM {name} WHERE last_month < first_month",
            ),
            expect_no_rows(
                db,
                f"{name}: a code has one name at a time",
                f"""SELECT a.code_digits, a.code, a.first_month, b.first_month
                    FROM {name} a JOIN {name} b
                      ON a.code_digits = b.code_digits AND a.code = b.code
                     AND a.first_month < b.first_month
                     AND b.first_month <= coalesce(a.last_month, DATE '9999-12-01')""",
            ),
        ]


def _decode(line: bytes) -> str:
    """A line of a name file as text: Windows-1252, or Latin-1 for the few bytes it lacks."""
    try:
        return line.decode("cp1252")
    except UnicodeDecodeError:
        return line.decode("latin-1")
