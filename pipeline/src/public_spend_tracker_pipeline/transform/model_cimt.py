"""The research build's model datasets: trade by month, code lists, and code continuity.

    imports_monthly, domestic_exports_monthly
        Every month's trade at full detail (code, country, province, US
        state), from the newest release of each year's file.
    import_codes_monthly, domestic_export_codes_monthly
        Every code that officially existed each month, with its names as they
        were that month. Imports: hs6, hs8 and hs10 (Statistics Canada names
        import codes at 6 and 10 digits only, so hs8 has no name). Exports:
        hs6 and hs8. Import and export 8-digit codes are different systems.
    code_continuity
        How much of each year's trade value is in codes that also had trade in
        the year before, and in the first year: a measure of how much a code
        revision (2017, 2022) breaks a time series, by code length and product
        group.

Every month and code comes from the data: the code lists cover the months the
trade data covers, and every traded code must have a name that month.
"""

from __future__ import annotations

from collections.abc import Sequence

import duckdb

from public_spend_tracker_pipeline.common.paths import MODEL
from public_spend_tracker_pipeline.common.settings import (
    ALL_PRODUCTS,
    CIMT_FIRST_YEAR,
    CIMT_SOURCE,
    IMPORTS,
    PRODUCT_GROUPS,
    CimtFlow,
)
from public_spend_tracker_pipeline.transform.base import (
    DECIMAL,
    WHOLE,
    CheckResult,
    Layout,
    Transformer,
    expect_no_rows,
    has_rows,
    no_duplicate_keys,
    no_missing_values,
    sql_table,
)

PREVIOUS_YEAR = "previous_year"
FIRST_YEAR = "first_year"


def trade_dataset(flow: CimtFlow) -> str:
    """The model dataset of a flow's trade, e.g. imports_monthly."""
    return f"{flow.flow}_monthly"


def codes_dataset(flow: CimtFlow) -> str:
    """The model dataset of a flow's codes, e.g. import_codes_monthly."""
    singular = "import" if flow.flow == IMPORTS else "domestic_export"
    return f"{singular}_codes_monthly"


def names_dataset(flow: CimtFlow) -> str:
    """The staged dataset of a flow's code names (see staged_cimt.StagedCimtNames)."""
    return f"cimt_{flow.flow}_names"


def code_column(flow: CimtFlow) -> str:
    """The trade dataset's code column: hs10 for imports, hs8 for exports."""
    return f"hs{flow.code_digits}"


class TradeMonthly(Transformer):
    """One flow's trade, every month at full detail, from each year's newest release.

    year_files  The staged datasets of the flow, one per year, e.g.
                ("cimt_imports_2012", ..., "cimt_imports_2026").
    """

    stage = MODEL
    reads = (CIMT_SOURCE,)

    def __init__(self, flow: CimtFlow, year_files: Sequence[str]) -> None:
        self.flow = flow
        self.name = trade_dataset(flow)
        self.description = (
            f"Canada's {flow.flow.replace('_', ' ')} each month by {code_column(flow)}, "
            "country, province and US state, in Canadian dollars"
        )
        self.inputs = tuple(year_files)
        code = code_column(flow)
        self.layout = Layout(
            keys=("year", "month", code, "country", "province", "state"),
            values={"value": WHOLE, "quantity": WHOLE},
            tracked=("unit",),
            ignored=("release",),
        )

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        """Each year's newest release, one after another."""
        code = code_column(self.flow)
        parts = [
            f"""SELECT year, month, code AS {code}, country, province, state,
                       value, quantity, unit, release
                FROM {year_file}
                WHERE release = (SELECT max(release) FROM {year_file})"""
            for year_file in self.inputs
        ]
        # No sorting: the rows are many, and nothing reads them in order.
        return db.sql("\nUNION ALL\n".join(parts))

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """Unique rows, and no month missing between the first and the last."""
        name = self.name
        return [
            has_rows(db, name),
            no_duplicate_keys(db, name, self.layout.keys),
            expect_no_rows(
                db,
                f"{name}: no month missing from {CIMT_FIRST_YEAR} to the latest",
                f"""WITH months AS (
                        SELECT DISTINCT make_date(year, month, 1) AS month_start FROM {name}),
                    expected AS (
                        SELECT unnest(generate_series(
                            DATE '{CIMT_FIRST_YEAR}-01-01',
                            (SELECT max(month_start) FROM months),
                            INTERVAL 1 MONTH))::DATE AS month_start)
                    SELECT month_start FROM expected
                    WHERE month_start NOT IN (SELECT month_start FROM months)""",
            ),
        ]


class CodesMonthly(Transformer):
    """Every code that existed each month, with the names valid that month."""

    stage = MODEL

    def __init__(self, flow: CimtFlow) -> None:
        self.flow = flow
        self.name = codes_dataset(flow)
        self.inputs = (names_dataset(flow), trade_dataset(flow))
        imports = flow.flow == IMPORTS
        self.description = (
            "Every import code (hs6, hs8, hs10) each month, with its names that month"
            if imports
            else "Every domestic export code (hs6, hs8) each month, with its names that month"
        )
        keys = ("year", "month", code_column(flow))
        tracked = (
            ("hs6", "hs6_name", "hs8", "hs10_name") if imports else ("hs6", "hs6_name", "hs8_name")
        )
        self.layout = Layout(keys=keys, tracked=tracked)

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        """The months the trade data covers, times the codes valid in each, with names."""
        digits, code = self.flow.code_digits, code_column(self.flow)
        names, trade = self.inputs
        detail_name = f"{code}_name"
        hs8 = "left(d.code, 8) AS hs8" if digits == 10 else "d.code AS hs8"
        columns = (
            f"m.year, m.month, left(d.code, 6) AS hs6, s.name_en AS hs6_name, {hs8}, "
            + (f"d.code AS {code}, d.name_en AS {detail_name}" if digits == 10 else
               f"d.name_en AS {detail_name}")
        )  # fmt: skip
        return db.sql(f"""
            WITH newest AS (
                SELECT * FROM {names} WHERE release = (SELECT max(release) FROM {names})
            ),
            months AS (
                SELECT DISTINCT year, month, make_date(year, month, 1) AS month_start FROM {trade}
            )
            SELECT {columns}
            FROM months m
            JOIN newest d
              ON d.code_digits = {digits}
             AND m.month_start BETWEEN d.first_month AND coalesce(d.last_month, DATE '9999-12-01')
            LEFT JOIN newest s
              ON s.code_digits = 6 AND s.code = left(d.code, 6)
             AND m.month_start BETWEEN s.first_month AND coalesce(s.last_month, DATE '9999-12-01')
            ORDER BY m.year, m.month, d.code
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """One row per code and month, every 6-digit name found, every traded code named."""
        name, code = self.name, code_column(self.flow)
        trade = trade_dataset(self.flow)
        return [
            has_rows(db, name),
            no_duplicate_keys(db, name, self.layout.keys),
            no_missing_values(db, name, ["hs6_name", f"{code}_name"]),
            expect_no_rows(
                db,
                f"{name}: every code traded in a month has a name that month",
                f"""SELECT DISTINCT t.year, t.month, t.{code} FROM {trade} t
                    ANTI JOIN {name} c
                      ON c.year = t.year AND c.month = t.month AND c.{code} = t.{code}""",
            ),
        ]


class CodeContinuity(Transformer):
    """How much of each year's trade is in codes also traded in an earlier year.

    For each flow, code length, product group and year, two comparisons:
    previous_year (the year before) and first_year (CIMT_FIRST_YEAR). A code
    "existed" in a year if it had any trade that year. The latest year may be
    part of a year.
    """

    name = "code_continuity"
    description = (
        "Share of each year's trade value in codes also traded the year before, "
        "and in the first year, by code length and product group"
    )
    stage = MODEL
    layout = Layout(
        keys=("flow", "code_digits", "product_group", "year", "comparison"),
        values={"value_total": WHOLE, "value_in_compared_codes": WHOLE, "pct_kept": DECIMAL},
        tracked=("compared_year",),
    )

    def __init__(self, flows: Sequence[CimtFlow]) -> None:
        self.flows = tuple(flows)
        self.inputs = tuple(trade_dataset(flow) for flow in self.flows)

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        """Value by code and year at each code length, then the share in earlier years' codes."""
        groups = sql_table(
            ["product_group", "chapter"],
            [(group, chapter) for group, chapters in PRODUCT_GROUPS.items()
             for chapter in chapters],
        )  # fmt: skip
        by_code = "\nUNION ALL\n".join(
            f"""SELECT '{flow.flow}' AS flow, {digits} AS code_digits, year,
                       left({code_column(flow)}, {digits}) AS code, sum(value) AS value
                FROM {trade_dataset(flow)} GROUP BY ALL"""
            for flow in self.flows
            for digits in sorted({6, 8, flow.code_digits})
        )
        return db.sql(f"""
            WITH by_code AS ({by_code}),
            grouped AS (
                SELECT b.*, '{ALL_PRODUCTS}' AS product_group FROM by_code b
                UNION ALL
                SELECT b.*, g.product_group FROM by_code b
                JOIN ({groups}) g ON g.chapter = left(b.code, 2)
            ),
            compared AS (
                SELECT g.*, '{PREVIOUS_YEAR}' AS comparison, g.year - 1 AS compared_year
                FROM grouped g WHERE g.year > {CIMT_FIRST_YEAR}
                UNION ALL
                SELECT g.*, '{FIRST_YEAR}', {CIMT_FIRST_YEAR}
                FROM grouped g WHERE g.year > {CIMT_FIRST_YEAR}
            )
            SELECT c.flow, c.code_digits, c.product_group, c.year, c.comparison,
                   c.compared_year,
                   sum(c.value) AS value_total,
                   coalesce(sum(c.value) FILTER (WHERE e.code IS NOT NULL), 0)
                       AS value_in_compared_codes,
                   round(100 * value_in_compared_codes / nullif(value_total, 0), 1) AS pct_kept
            FROM compared c
            LEFT JOIN (SELECT DISTINCT flow, code_digits, year, code FROM by_code) e
              ON e.flow = c.flow AND e.code_digits = c.code_digits
             AND e.year = c.compared_year AND e.code = c.code
            GROUP BY ALL
            ORDER BY c.flow, c.code_digits, c.product_group, c.comparison, c.year
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        name = self.name
        return [
            has_rows(db, name),
            no_duplicate_keys(db, name, self.layout.keys),
            expect_no_rows(
                db,
                f"{name}: shares between 0 and 100",
                f"SELECT * FROM {name} WHERE pct_kept NOT BETWEEN 0 AND 100",
            ),
        ]
