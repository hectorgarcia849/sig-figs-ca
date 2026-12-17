"""The tariff tables: the measure registry (common/tariff_measures.py) joined to the downloads.

    tariff_measures           one row per measure: act, title, dates for Canada,
                              headline rate, scope
    tariff_measure_documents  one row per document behind a measure, with its
                              title, date and link from the downloaded tables
    tariff_product_spells     one row per measure, product list, code and
                              period: the dates the code was covered (both
                              inclusive; to_date empty while still covered),
                              its rate, the act, and the document that added it

How a product list's periods are worked out depends on where its codes come from:

    a Chapter 99 list   from every tariff schedule release (hts_list_codes): a
                        code is covered from the release it first appears in
                        until the release it disappears from. Each change is
                        dated to the registry's Change for it (the document's
                        effective date); a change with none keeps the release's
                        start date, and from_basis/to_basis say so.
    a Gazette schedule  the order's schedule (gazette_schedule_items), for the
                        list's dates, less any Removal.
    a CBP list          the list's codes (cbp_energy_codes), for the list's dates.
    written codes       as written in the registry, for the list's dates.

Every period is then cut to the list's dates for Canada and split where its
rate changes.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import duckdb

from public_spend_tracker_pipeline.common.paths import MODEL
from public_spend_tracker_pipeline.common.settings import (
    CANADA_GAZETTE_SOURCE,
    CBP_SOURCE,
    FEDERAL_REGISTER_SOURCE,
    USITC_HTS_SOURCE,
)
from public_spend_tracker_pipeline.common.tariff_measures import (
    ALL,
    CANADA_GAZETTE,
    CBP_BULLETIN,
    DUTY,
    FEDERAL_REGISTER,
    GOODS,
    MEASURES,
    SPECIAL,
    CbpList,
    GazetteSchedule,
    HtsList,
    Measure,
    ProductList,
    Written,
)
from public_spend_tracker_pipeline.transform.base import (
    CheckResult,
    Layout,
    Transformer,
    expect_no_rows,
    has_rows,
    no_duplicate_keys,
    sql_table,
)

WORK_TABLE_PREFIX = "work_"
ROWS_PER_INSERT = 500
# A change seen in a tariff schedule release is matched to a registry Change
# dated up to this many days after the release's start (releases are sometimes
# published a few days before a change takes effect).
DAYS_AHEAD_TO_MATCH = 5
LEGAL = "legal_effective"
RATE_CHANGE = "rate_change"
CHAPTERS_98_99 = ("98", "99")


def _load(db: duckdb.DuckDBPyConnection, table: str, columns: dict[str, str], rows: list) -> None:
    definition = ", ".join(f"{name} {kind}" for name, kind in columns.items())
    db.sql(f"CREATE OR REPLACE TEMP TABLE {table} ({definition})")
    for start in range(0, len(rows), ROWS_PER_INSERT):
        db.sql(
            f"INSERT INTO {table} {sql_table(list(columns), rows[start : start + ROWS_PER_INSERT])}"
        )


# --- tariff_measures ------------------------------------------------------------

MEASURE_COLUMNS = {
    "measure_id": "VARCHAR",
    "country": "VARCHAR",
    "authority": "VARCHAR",
    "act": "VARCHAR",
    "title": "VARCHAR",
    "scope": "VARCHAR",
    "canada_from": "DATE",
    "canada_to": "DATE",
    "rate_summary": "VARCHAR",
    "note": "VARCHAR",
    "product_lists": "INTEGER",
    "documents": "INTEGER",
}


# The download groups the tariff tables need complete: they join the measures
# (written in code) to every one of them, so the research build makes them only
# once every trade source has been downloaded in full.
TRADE_SOURCES = (USITC_HTS_SOURCE, CBP_SOURCE, FEDERAL_REGISTER_SOURCE, CANADA_GAZETTE_SOURCE)


class TariffMeasures(Transformer):
    """One row per measure in the registry."""

    name = "tariff_measures"
    description = "Every tariff on Canadian goods and every Canadian counter-tariff, since 2018"
    stage = MODEL
    needs = TRADE_SOURCES
    layout = Layout(
        keys=("measure_id",), tracked=tuple(c for c in MEASURE_COLUMNS if c != "measure_id")
    )

    def __init__(self, measures: Sequence[Measure] = MEASURES) -> None:
        self.measures = measures

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        rows = [
            (
                m.measure_id,
                m.country,
                m.authority,
                m.act,
                m.title,
                m.scope,
                m.canada_from,
                m.canada_to,
                m.rate_summary,
                m.note,
                len(m.lists),
                len(m.documents),
            )
            for m in self.measures
        ]
        _load(db, WORK_TABLE_PREFIX + self.name, MEASURE_COLUMNS, rows)
        return db.sql(
            f"SELECT * FROM {WORK_TABLE_PREFIX}{self.name} ORDER BY canada_from, measure_id"
        )

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        return [
            has_rows(db, self.name),
            no_duplicate_keys(db, self.name, self.layout.keys),
            expect_no_rows(
                db,
                f"{self.name}: no measure ends before it starts",
                f"SELECT * FROM {self.name} WHERE canada_to < canada_from",
            ),
        ]


# --- tariff_measure_documents -------------------------------------------------------

DOCUMENT_COLUMNS = {
    "measure_id": "VARCHAR",
    "kind": "VARCHAR",
    "document_id": "VARCHAR",
    "role": "VARCHAR",
    "label": "VARCHAR",
    "title": "VARCHAR",
    "published": "DATE",
    "url": "VARCHAR",
}


class TariffMeasureDocuments(Transformer):
    """One row per document behind a measure, its title, date and link taken from the downloads."""

    name = "tariff_measure_documents"
    description = "The documents behind each tariff measure, with titles, dates and links"
    stage = MODEL
    needs = TRADE_SOURCES
    inputs = ("federal_register_documents", "gazette_instruments")
    layout = Layout(
        keys=("measure_id", "kind", "document_id"),
        tracked=("role", "label", "title", "published", "url", "citation", "downloaded"),
    )

    def __init__(self, measures: Sequence[Measure] = MEASURES) -> None:
        self.measures = measures

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        rows = [
            (
                m.measure_id,
                d.kind,
                d.id,
                d.role,
                d.label,
                d.title or None,
                d.published,
                d.url or None,
            )
            for m in self.measures
            for d in m.documents
        ]
        work = WORK_TABLE_PREFIX + self.name
        _load(db, work, DOCUMENT_COLUMNS, rows)
        return db.sql(f"""
            SELECT r.measure_id, r.kind, r.document_id, r.role, r.label,
                   coalesce(f.title, g.title, r.title) AS title,
                   coalesce(f.publication_date, g.issue_date, r.published) AS published,
                   coalesce(f.html_url, g.page_url, r.url) AS url,
                   f.citation,
                   CASE r.kind
                       WHEN '{FEDERAL_REGISTER}' THEN f.document_number IS NOT NULL
                       WHEN '{CANADA_GAZETTE}' THEN g.registration_number IS NOT NULL
                       ELSE NULL END AS downloaded
            FROM {work} r
            LEFT JOIN federal_register_documents f
              ON r.kind = '{FEDERAL_REGISTER}' AND f.document_number = r.document_id
            LEFT JOIN gazette_instruments g
              ON r.kind = '{CANADA_GAZETTE}' AND g.registration_number = r.document_id
            ORDER BY r.measure_id, published, r.document_id
        """)

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        return [
            has_rows(db, self.name),
            no_duplicate_keys(db, self.name, self.layout.keys),
            expect_no_rows(
                db,
                f"{self.name}: every Federal Register and Gazette document is downloaded",
                f"SELECT measure_id, kind, document_id FROM {self.name} "
                f"WHERE kind <> '{CBP_BULLETIN}' AND NOT downloaded",
            ),
        ]


# --- tariff_product_spells ---------------------------------------------------------


@dataclass
class Spell:
    """A code covered by a list from one day to another (to None: still covered)."""

    code: str
    start: date
    end: date | None
    start_basis: str
    end_basis: str
    added_by: str | None
    removed_by: str | None = None


def _day_before(day: date) -> date:
    return day - timedelta(days=1)


def hts_spells(
    product_list: ProductList,
    releases: Sequence[tuple[date, str]],
    codes_by_release: dict[date, set[str]],
) -> list[Spell]:
    """A Chapter 99 list's periods, from the releases it appears in (see the module's notes)."""
    open_spells: dict[str, Spell] = {}
    done: list[Spell] = []
    previous_start: date | None = None
    seen = False
    for start, name in releases:
        current = codes_by_release.get(start, set())
        latest_match = start + timedelta(days=DAYS_AHEAD_TO_MATCH)
        matching = [
            c
            for c in product_list.changes
            if (previous_start is None or c.day > previous_start) and c.day <= latest_match
        ]
        if matching:
            change = max(matching, key=lambda c: c.day)
            day, basis, document = change.day, LEGAL, change.document
        else:
            day, basis, document = start, f"hts_release:{name}", None
        if current and not seen:  # the list's first appearance: its own start
            seen = True
            day, basis, document = product_list.applies_from, LEGAL, product_list.added_by
        for code in sorted(set(open_spells) - current):
            spell = open_spells.pop(code)
            spell.end, spell.end_basis, spell.removed_by = _day_before(day), basis, document
            done.append(spell)
        for code in sorted(current - set(open_spells)):
            open_spells[code] = Spell(code, day, None, basis, "", document)
        previous_start = start
    return done + list(open_spells.values())


def _in_window(spells: list[Spell], product_list: ProductList) -> list[Spell]:
    """Cut each period to the list's dates for Canada; drop periods outside them."""
    kept = []
    first, last = product_list.applies_from, product_list.applies_to
    for spell in spells:
        if last and spell.start > last:
            continue
        if spell.end is not None and spell.end < first:
            continue
        if spell.start < first:
            spell.start, spell.start_basis, spell.added_by = first, LEGAL, product_list.added_by
        if last and (spell.end is None or spell.end > last):
            spell.end, spell.end_basis = last, LEGAL
        kept.append(spell)
    return kept


def _gazette_codes(
    source: GazetteSchedule, schedules: dict[str, list[tuple[str, list[str]]]]
) -> list[str]:
    """A Gazette schedule's items, less its minus schedules and exclusions, filtered by chapter."""

    def items(number: str, schedule: str) -> list[str]:
        """The first schedule with this number that lists any items (wrappers list none)."""
        for name, codes in schedules.get(number, []):
            listed = [code for code in codes if code]
            if name == schedule and listed:
                return listed
        return []

    left_out = {code for number, schedule in source.minus for code in items(number, schedule)}
    left_out |= set(source.exclude)
    codes = [c for c in items(source.registration_number, source.schedule) if c not in left_out]
    if source.chapters == GOODS:
        return [c for c in codes if not c.startswith(CHAPTERS_98_99)]
    if source.chapters == SPECIAL:
        return [c for c in codes if c.startswith(CHAPTERS_98_99)]
    if source.chapters == ALL:
        return codes
    raise ValueError(f"unknown chapters setting {source.chapters!r}")


SPELL_COLUMNS = {
    "country": "VARCHAR",
    "measure_id": "VARCHAR",
    "authority": "VARCHAR",
    "act": "VARCHAR",
    "list_id": "VARCHAR",
    "list_label": "VARCHAR",
    "heading": "VARCHAR",
    "treatment": "VARCHAR",
    "code": "VARCHAR",
    "code_digits": "INTEGER",
    "hs6": "VARCHAR",
    "rate_pct": "DOUBLE",
    "rate_note": "VARCHAR",
    "from_date": "DATE",
    "to_date": "DATE",
    "from_basis": "VARCHAR",
    "to_basis": "VARCHAR",
    "added_by": "VARCHAR",
    "removed_by": "VARCHAR",
    "rate_document": "VARCHAR",
    "list_note": "VARCHAR",
}


class TariffProductSpells(Transformer):
    """One row per measure, list, code and period, with the rate and the act."""

    name = "tariff_product_spells"
    description = "Every product code each tariff measure covered, with dates, rate and act"
    stage = MODEL
    needs = TRADE_SOURCES
    inputs = ("hts_list_codes", "gazette_schedule_items", "cbp_energy_codes")
    layout = Layout(
        keys=("measure_id", "list_id", "code", "from_date"),
        tracked=tuple(
            c for c in SPELL_COLUMNS if c not in ("measure_id", "list_id", "code", "from_date")
        ),
    )

    def __init__(
        self, hts_releases: Sequence[tuple[date, str]] = (), measures: Sequence[Measure] = MEASURES
    ) -> None:
        self.hts_releases = sorted(hts_releases)
        self.measures = measures

    def transform(self, db: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
        hts: dict[str, dict[date, set[str]]] = defaultdict(lambda: defaultdict(set))
        for release, list_id, code in db.sql(
            "SELECT release, list_id, code FROM hts_list_codes"
        ).fetchall():
            hts[list_id][release].add(code)
        schedules: dict[str, list[tuple[str, list[str]]]] = defaultdict(list)
        for number, _, schedule, items in db.sql("""
            SELECT registration_number, schedule_index, any_value(schedule),
                   list(tariff_item ORDER BY position)
            FROM gazette_schedule_items GROUP BY 1, 2 ORDER BY 1, 2
        """).fetchall():
            schedules[number].append((schedule, items))
        cbp: dict[str, list[str]] = defaultdict(list)
        for list_name, code in db.sql(
            "SELECT list_name, hts_code FROM cbp_energy_codes ORDER BY first_row"
        ).fetchall():
            cbp[list_name].append(code)

        rows = []
        for measure in self.measures:
            for product_list in measure.lists:
                for spell in self._spells(product_list, hts, schedules, cbp):
                    rows += self._rows(measure, product_list, spell)
        _load(db, WORK_TABLE_PREFIX + self.name, SPELL_COLUMNS, rows)
        return db.sql(
            f"SELECT * FROM {WORK_TABLE_PREFIX}{self.name} "
            "ORDER BY country, measure_id, list_id, code, from_date"
        )

    def _spells(self, product_list, hts, schedules, cbp) -> list[Spell]:
        source = product_list.source
        if isinstance(source, HtsList):
            spells = hts_spells(product_list, self.hts_releases, hts.get(source.list_id, {}))
            return _in_window(spells, product_list)
        if isinstance(source, Written):
            codes = list(source.codes)
        elif isinstance(source, GazetteSchedule):
            codes = _gazette_codes(source, schedules)
        elif isinstance(source, CbpList):
            codes = cbp.get(source.name, [])
        else:
            raise ValueError(f"{product_list.list_id}: unknown source {source!r}")
        spells = []
        for code in dict.fromkeys(codes):
            spell = Spell(
                code,
                product_list.applies_from,
                product_list.applies_to,
                LEGAL,
                LEGAL if product_list.applies_to else "",
                product_list.added_by,
            )
            for removal in product_list.removals:
                if code in removal.codes:
                    spell.end, spell.removed_by = _day_before(removal.day), removal.document
            spells.append(spell)
        return spells

    def _rows(self, measure: Measure, product_list: ProductList, spell: Spell) -> list[tuple]:
        """The spell split at the list's rate changes, one row per rate period."""
        rows = []
        digits = spell.code.replace(".", "")
        for period in product_list.rates:
            start = max(spell.start, period.start)
            ends = [d for d in (spell.end, period.end) if d is not None]
            end = min(ends) if ends else None
            if end is not None and start > end:
                continue
            rows.append(
                (
                    measure.country,
                    measure.measure_id,
                    measure.authority,
                    measure.act,
                    product_list.list_id,
                    product_list.label,
                    product_list.heading or None,
                    product_list.treatment,
                    spell.code,
                    len(digits),
                    digits[:6] if len(digits) >= 6 else None,
                    period.rate_pct,
                    period.note or None,
                    start,
                    end,
                    spell.start_basis if start == spell.start else RATE_CHANGE,
                    (spell.end_basis if end == spell.end else RATE_CHANGE) or None,
                    spell.added_by if start == spell.start else period.document,
                    spell.removed_by if end == spell.end else None,
                    period.document,
                    product_list.note or None,
                )
            )
        return rows

    def checks(self, db: duckdb.DuckDBPyConnection) -> list[CheckResult]:
        name = self.name
        results = [
            has_rows(db, name),
            no_duplicate_keys(db, name, self.layout.keys),
            expect_no_rows(
                db,
                f"{name}: no period ends before it starts",
                f"SELECT * FROM {name} WHERE to_date < from_date",
            ),
            expect_no_rows(
                db,
                f"{name}: a code's periods in one list never overlap",
                f"""SELECT a.measure_id, a.list_id, a.code, a.from_date, b.from_date
                    FROM {name} a JOIN {name} b
                      ON a.measure_id = b.measure_id AND a.list_id = b.list_id AND a.code = b.code
                     AND a.from_date < b.from_date
                     AND b.from_date <= coalesce(a.to_date, DATE '9999-12-31')""",
            ),
            expect_no_rows(
                db,
                f"{name}: every duty on goods has a rate",
                f"SELECT * FROM {name} WHERE treatment = '{DUTY}' AND rate_pct IS NULL "
                "AND NOT starts_with(code, '98') AND NOT starts_with(code, '99')",
            ),
        ]
        lists = [(m.measure_id, pl.list_id) for m in self.measures for pl in m.lists]
        empty = sql_table(["measure_id", "list_id"], lists)
        results.append(
            expect_no_rows(
                db,
                f"{name}: every product list in the registry has products",
                f"SELECT r.* FROM ({empty}) r LEFT JOIN {name} s USING (measure_id, list_id) "
                "WHERE s.code IS NULL",
            )
        )
        # A Chapter 99 list missing from a release that started while it was in force
        # means a rule in transform/hts_lists.py no longer finds it.
        expected = [
            (pl.list_id, start)
            for m in self.measures
            for pl in m.lists
            if isinstance(pl.source, HtsList)
            for start, _ in self.hts_releases
            if pl.applies_from <= start and (pl.applies_to is None or start <= pl.applies_to)
        ]
        if expected:
            wanted = sql_table(["list_id", "release"], expected)
            results.append(
                expect_no_rows(
                    db,
                    f"{name}: every Chapter 99 list is found in every release while in force",
                    f"""SELECT w.list_id, w.release FROM ({wanted}) w
                    WHERE NOT EXISTS (SELECT 1 FROM hts_list_codes h
                                      WHERE h.list_id = w.list_id AND h.release = w.release)""",
                )
            )
        return results
