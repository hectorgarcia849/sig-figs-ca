"""Canada's trade with each partner, from two Statistics Canada tables, for the owner's research.

Two datasets, each from the newest release of one staged table (the tables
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

    Statistics Canada's partner lists mix countries, regions and groups that
    overlap (the "supplementary items", such as the EFTA or CARICOM countries,
    are also counted in their regions), so add rows up with care. The
    services balance is published as is: it does not always equal exports
    minus imports, because some country figures are suppressed.

Both also have:

    value            in dollars (Statistics Canada publishes millions)
    status           Statistics Canada's quality code, e.g. "x" suppressed to
                     protect confidentiality, ".." not available; empty if none.
                     A row with no value always has one.
    revision_status  "preliminary", "revised" or empty
    release, source_id, vector   which release and series each row comes from
"""

from __future__ import annotations

import duckdb

from public_spend_tracker_pipeline.common.paths import MODEL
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

# Statistics Canada's quality codes that come with no value.
NO_VALUE_STATUSES = ("..", "...", "x", "F")

# Each figure is published to the nearest $100,000 (one decimal, in millions),
# so the balance and exports minus imports can differ by up to three roundings.
MERCHANDISE_ROUNDING_DOLLARS = 150_000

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


def statcan_trade_model_transformers(staged_names: set[str] | None = None) -> list[Transformer]:
    """The model transformers whose staged table was downloaded (both, if not given)."""
    model: list[Transformer] = [PartnerTradeMonthly(), ServicesTradeAnnual()]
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
    """SQL for the columns both datasets end with: value, status, ... vector."""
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
