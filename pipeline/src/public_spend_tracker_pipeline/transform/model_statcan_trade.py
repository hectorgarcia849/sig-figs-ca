"""Canada's trade with each partner, from three Statistics Canada tables, for the owner's research.

Three datasets, each from the newest release of one staged table (the tables
are listed in settings.RESEARCH_STATCAN_TABLES):

    partner_trade_monthly   from 12-10-0011 (trade_by_partner_monthly)
        Merchandise imports, exports and the trade balance with all countries,
        the European Union and Canada's principal trading partners, every month
        from January 1997.

        month                 first day of the month
        partner               Statistics Canada's name: "All countries",
                              "United States", "European Union"...
        flow                  import, export or balance
        basis                 customs (goods crossing the border, as in the
                              CIMT files) or balance_of_payments (adjusted to
                              changes of ownership, as in the national accounts)
        seasonal_adjustment   unadjusted or seasonally_adjusted

    Statistics Canada publishes the balance only on a balance-of-payments,
    seasonally adjusted basis; imports and exports come in all four.

    services_trade_annual   from 36-10-0007 (services_trade_by_country_annual)
        Trade in services by category with all countries, regions and
        selected countries, every year from 1990.

        year                  the calendar year
        country               Statistics Canada's name: "All countries",
                              "United States", "Europe", "Other Africa"...
        category              Services (the total), Travel, Commercial
                              services, Transportation and government
                              services, Transportation services, Government
                              services
        flow                  import, export or balance

    provincial_trade_monthly   from 12-10-0175 (trade_by_province_monthly)
        Merchandise imports, domestic exports and re-exports by province or
        territory, product section and principal trading partner, every month
        from January 1997, on a customs basis, not seasonally adjusted.

        month                 first day of the month
        province              our code: "ca" for Canada, "on", "qc"... as in
                              settings.JURISDICTIONS, and "nt_nu" for the
                              Northwest Territories including Nunavut, which
                              Statistics Canada reports as one area until
                              March 1999 ("nt" and "nu" start in April 1999)
        flow                  import, domestic_export or re_export
        product               Statistics Canada's name for the product
                              section (NAPCS 2022): "Total of all
                              merchandise", "Energy products"...
        product_code          its code: "C11" to "C23"; empty for the total
        partner               Statistics Canada's name: "All countries",
                              "United States"... and "Other countries" for
                              every country not named

    Imports are counted in the province where the goods cleared customs,
    which is not always where they were used. Re-exports are published for
    Canada only. The provinces and territories add up to Canada, the product
    sections to the total, and the named partners plus "Other countries" to
    "All countries", each within rounding: the build checks all three.

    Statistics Canada's partner lists in the other two tables mix countries,
    regions and groups that overlap (the "supplementary items", such as the
    EFTA or CARICOM countries, are also counted in their regions), so add rows
    up with care. The services balance is published as is: it does not always
    equal exports minus imports, because some country figures are suppressed.

All three also have:

    value            in dollars (Statistics Canada publishes millions, or
                     thousands for 12-10-0175)
    status           Statistics Canada's quality code, e.g. "x" suppressed to
                     protect confidentiality, ".." not available; empty if none.
                     A row with no value always has one.
    revision_status  "preliminary", "revised" or empty
    release, source_id, vector   which release and series each row comes from
"""

from __future__ import annotations

import duckdb

from public_spend_tracker_pipeline.common.paths import MODEL
from public_spend_tracker_pipeline.common.settings import JURISDICTIONS
from public_spend_tracker_pipeline.transform.base import (
    WHOLE,
    CheckResult,
    Layout,
    Transformer,
    expect_no_rows,
    no_duplicate_keys,
    no_missing_values,
    sql_text,
)
from public_spend_tracker_pipeline.transform.statcan_sql import (
    full_value,
    latest_release,
    revision_status,
    source_id,
)

# The staged datasets read here (named in settings.RESEARCH_STATCAN_TABLES).
TRADE_BY_PARTNER_DATASET = "trade_by_partner_monthly"
SERVICES_TRADE_DATASET = "services_trade_by_country_annual"
TRADE_BY_PROVINCE_DATASET = "trade_by_province_monthly"

# Our names for Statistics Canada's labels. A label not listed here becomes
# empty, which fails the missing-value checks: the build stops rather than guess.
IMPORT, EXPORT, BALANCE = "import", "export", "balance"
MERCHANDISE_FLOWS = {"Import": IMPORT, "Export": EXPORT, "Trade Balance": BALANCE}
SERVICES_FLOWS = {"imports": IMPORT, "exports": EXPORT, "balances": BALANCE}
BASES = {"Customs": "customs", "Balance of payments": "balance_of_payments"}
SEASONAL_ADJUSTMENTS = {
    "Unadjusted": "unadjusted",
    "Seasonally adjusted": "seasonally_adjusted",
}
PROVINCIAL_FLOWS = {
    "Import": IMPORT,
    "Domestic export": "domestic_export",
    "Re-export": "re_export",
}

# Our code for each place in 12-10-0175: the usual ones, plus the Northwest
# Territories and Nunavut reported together until March 1999.
NWT_INCLUDING_NUNAVUT_CODE = "nt_nu"
PROVINCE_CODES = {
    **{place.statcan_name: place.code for place in JURISDICTIONS},
    "Northwest Territories including Nunavut": NWT_INCLUDING_NUNAVUT_CODE,
}
CANADA_CODE = "ca"

# The rows of 12-10-0175 that the other rows add up to.
ALL_MERCHANDISE = "Total of all merchandise"
ALL_COUNTRIES = "All countries"

# Statistics Canada's quality codes that come with no value.
NO_VALUE_STATUSES = ("..", "...", "x", "F")

# Each figure is published to the nearest $100,000 (one decimal, in millions),
# so the balance and exports minus imports can differ by up to three roundings.
MERCHANDISE_ROUNDING_DOLLARS = 150_000

# 12-10-0175 publishes each figure to the nearest $1,000, so a sum of parts
# can differ from its published total by up to half of that for each part.
PROVINCIAL_ROUNDING_DOLLARS_PER_PART = 500

# The services label puts the flow after the category: "Travel, exports".
SERVICES_LABEL_PATTERN = r"^(.+), ([a-z]+)$"

SHARED_TRACKED = ("status", "revision_status")
SHARED_IGNORED = ("release", "source_id", "vector")


class PartnerTradeMonthly(Transformer):
    """Merchandise trade with each principal partner, by month, flow, basis and adjustment.

    Columns: month, partner, flow, basis, seasonal_adjustment, value, status,
    revision_status, release, source_id, vector.
    """

    name = "partner_trade_monthly"
    description = "Merchandise trade with Canada's principal partners, monthly, from 1997"
    stage = MODEL
    inputs = (TRADE_BY_PARTNER_DATASET,)
    layout = Layout(
        keys=("partner", "flow", "basis", "seasonal_adjustment", "month"),
        values={"value": WHOLE},
        tracked=SHARED_TRACKED,
        ignored=SHARED_IGNORED,
    )

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        return db.sql(f"""
            SELECT
                t.period_start AS month,
                t.partner_en AS partner,
                {_renamed("t.trade_en", MERCHANDISE_FLOWS)} AS flow,
                {_renamed("t.basis_en", BASES)} AS basis,
                {_renamed("t.seasonal_adjustment_en", SEASONAL_ADJUSTMENTS)}
                    AS seasonal_adjustment,
                {_shared_columns("t", TRADE_BY_PARTNER_DATASET)}
            FROM {TRADE_BY_PARTNER_DATASET} AS t
            WHERE t.release = {latest_release(TRADE_BY_PARTNER_DATASET)}
            ORDER BY partner, flow, basis, seasonal_adjustment, month
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """Unique, labelled, values present unless flagged, and the balance adds up."""
        return [
            no_duplicate_keys(db, self.name, self.layout.keys),
            no_missing_values(db, self.name, self.layout.keys),
            _values_missing_only_when_flagged(db, self.name),
            expect_no_rows(
                db,
                f"{self.name}: the balance is exports minus imports, within rounding",
                f"""SELECT b.partner, b.basis, b.seasonal_adjustment, b.month,
                        b.value AS balance, e.value - i.value AS exports_minus_imports
                    FROM {self.name} AS b
                    JOIN {self.name} AS e USING (partner, basis, seasonal_adjustment, month)
                    JOIN {self.name} AS i USING (partner, basis, seasonal_adjustment, month)
                    WHERE b.flow = {sql_text(BALANCE)}
                      AND e.flow = {sql_text(EXPORT)}
                      AND i.flow = {sql_text(IMPORT)}
                      AND abs(b.value - (e.value - i.value)) > {MERCHANDISE_ROUNDING_DOLLARS}""",
            ),
        ]


class ServicesTradeAnnual(Transformer):
    """Trade in services with each country or region, by year, category and flow.

    Columns: year, country, category, flow, value, status, revision_status,
    release, source_id, vector.
    """

    name = "services_trade_annual"
    description = "Trade in services by category and country, yearly, from 1990"
    stage = MODEL
    inputs = (SERVICES_TRADE_DATASET,)
    layout = Layout(
        keys=("country", "category", "flow", "year"),
        values={"value": WHOLE},
        tracked=SHARED_TRACKED,
        ignored=SHARED_IGNORED,
    )

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        pattern = sql_text(SERVICES_LABEL_PATTERN)
        return db.sql(f"""
            SELECT
                CAST(s.ref_date AS INTEGER) AS year,
                s.country_en AS country,
                NULLIF(regexp_extract(s.category_en, {pattern}, 1), '') AS category,
                {_renamed(f"regexp_extract(s.category_en, {pattern}, 2)", SERVICES_FLOWS)}
                    AS flow,
                {_shared_columns("s", SERVICES_TRADE_DATASET)}
            FROM {SERVICES_TRADE_DATASET} AS s
            WHERE s.release = {latest_release(SERVICES_TRADE_DATASET)}
            ORDER BY country, category, flow, year
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """Unique, labelled, and values present unless Statistics Canada flags them."""
        return [
            no_duplicate_keys(db, self.name, self.layout.keys),
            no_missing_values(db, self.name, self.layout.keys),
            _values_missing_only_when_flagged(db, self.name),
        ]


class ProvincialTradeMonthly(Transformer):
    """Merchandise trade by province, flow, product section and partner, by month.

    Columns: month, province, flow, product, partner, value, product_code,
    status, revision_status, release, source_id, vector.
    """

    name = "provincial_trade_monthly"
    description = (
        "Merchandise trade by province, product section and principal partner, monthly, from 1997"
    )
    stage = MODEL
    inputs = (TRADE_BY_PROVINCE_DATASET,)
    layout = Layout(
        keys=("province", "flow", "product", "partner", "month"),
        values={"value": WHOLE},
        tracked=("product_code", *SHARED_TRACKED),
        ignored=SHARED_IGNORED,
    )

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        return db.sql(f"""
            SELECT
                p.period_start AS month,
                {_renamed("p.geo_en", PROVINCE_CODES)} AS province,
                {_renamed("p.trade_en", PROVINCIAL_FLOWS)} AS flow,
                p.product_en AS product,
                p.partner_en AS partner,
                p.product_code,
                {_shared_columns("p", TRADE_BY_PROVINCE_DATASET)}
            FROM {TRADE_BY_PROVINCE_DATASET} AS p
            WHERE p.release = {latest_release(TRADE_BY_PROVINCE_DATASET)}
            ORDER BY province, flow, product, partner, month
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        """Unique, labelled, values present unless flagged, and the parts add up to totals."""
        return [
            no_duplicate_keys(db, self.name, self.layout.keys),
            no_missing_values(db, self.name, self.layout.keys),
            _values_missing_only_when_flagged(db, self.name),
            self._parts_add_up(
                db,
                "the provinces and territories add up to Canada",
                total=f"province = {sql_text(CANADA_CODE)}",
                parts=f"province <> {sql_text(CANADA_CODE)}",
                shared=("month", "flow", "product", "partner"),
            ),
            self._parts_add_up(
                db,
                "the product sections add up to all merchandise",
                total=f"product = {sql_text(ALL_MERCHANDISE)}",
                parts=f"product <> {sql_text(ALL_MERCHANDISE)}",
                shared=("month", "province", "flow", "partner"),
            ),
            self._parts_add_up(
                db,
                "the partners add up to all countries",
                total=f"partner = {sql_text(ALL_COUNTRIES)}",
                parts=f"partner <> {sql_text(ALL_COUNTRIES)}",
                shared=("month", "province", "flow", "product"),
            ),
        ]

    def _parts_add_up(
        self,
        db: duckdb.DuckDBPyConnection,
        what: str,
        total: str,
        parts: str,
        shared: tuple[str, ...],
    ) -> CheckResult:
        """Each total equals the sum of its parts, within rounding.

        total and parts are SQL conditions picking the total rows and the part
        rows; shared are the columns a total and its parts have in common. A
        total with no parts (re-exports have no provinces) is not checked, nor
        is one where a value is missing, since a missing part cannot be added.
        """
        joined = ", ".join(shared)
        return expect_no_rows(
            db,
            f"{self.name}: {what}, within rounding",
            f"""WITH totals AS (
                    SELECT {joined}, value AS total FROM {self.name} WHERE {total}
                ),
                parts AS (
                    SELECT {joined}, sum(value) AS parts, count(*) AS part_count,
                           count(value) AS parts_with_value
                    FROM {self.name} WHERE {parts}
                    GROUP BY {joined}
                )
                SELECT * FROM totals JOIN parts USING ({joined})
                WHERE part_count = parts_with_value AND total IS NOT NULL
                  AND abs(total - parts) > part_count * {PROVINCIAL_ROUNDING_DOLLARS_PER_PART}""",
        )


def statcan_trade_model_transformers(staged_names: set[str] | None = None) -> list[Transformer]:
    """The model transformers whose staged table was downloaded (all, if not given)."""
    model: list[Transformer] = [
        PartnerTradeMonthly(),
        ServicesTradeAnnual(),
        ProvincialTradeMonthly(),
    ]
    if staged_names is None:
        return model
    return [t for t in model if set(t.inputs) <= staged_names]


# --- Shared SQL ---------------------------------------------------------------


def _renamed(column: str, names: dict[str, str]) -> str:
    """SQL giving our name for a Statistics Canada label, or NULL for one we do not know."""
    cases = " ".join(
        f"WHEN {sql_text(label)} THEN {sql_text(ours)}" for label, ours in names.items()
    )
    return f"CASE {column} {cases} END"


def _shared_columns(alias: str, dataset: str) -> str:
    """SQL for the columns every dataset here ends with: value, status, ... vector."""
    return f"""CAST(round({full_value(alias)}) AS BIGINT) AS value,
                NULLIF({alias}.status, '') AS status,
                {revision_status(alias)} AS revision_status,
                {alias}.release,
                {sql_text(source_id(dataset))} AS source_id,
                {alias}.vector"""


def _values_missing_only_when_flagged(db: duckdb.DuckDBPyConnection, dataset: str) -> CheckResult:
    """A row without a value must carry Statistics Canada's reason for it."""
    flags = ", ".join(sql_text(code) for code in NO_VALUE_STATUSES)
    return expect_no_rows(
        db,
        f"{dataset}: a value is missing only where Statistics Canada says why",
        f"SELECT * FROM {dataset} WHERE value IS NULL AND coalesce(status, '') NOT IN ({flags})",
    )
