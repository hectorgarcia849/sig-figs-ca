"""Tests for the tariff tables: how the measure registry and the downloaded lists become
tariff_measures, tariff_measure_documents and tariff_product_spells.

The input tables are made up and put straight into DuckDB; the registry
entries are small ones written here, not the real registry.
"""

from datetime import date

import duckdb

from public_spend_tracker_pipeline.common import tariff_measures as reg
from public_spend_tracker_pipeline.common.tariff_measures import (
    BAN,
    Change,
    GazetteSchedule,
    HtsList,
    Measure,
    ProductList,
    RatePeriod,
    Removal,
    Written,
)
from public_spend_tracker_pipeline.transform.base import sql_table
from public_spend_tracker_pipeline.transform.model_tariffs import (
    TariffMeasureDocuments,
    TariffMeasures,
    TariffProductSpells,
)

D = date
RELEASES = [
    (D(2026, 1, 1), "r1"),
    (D(2026, 3, 1), "r2"),
    (D(2026, 5, 1), "r3"),
    (D(2026, 7, 1), "r4"),
]


def inputs(hts_rows=(), schedule_rows=(), cbp_rows=()):
    db = duckdb.connect()
    db.sql("CREATE TABLE hts_list_codes (release DATE, list_id VARCHAR, code VARCHAR)")
    if hts_rows:
        db.sql(f"INSERT INTO hts_list_codes {sql_table(['r', 'l', 'c'], hts_rows)}")
    db.sql("""CREATE TABLE gazette_schedule_items (registration_number VARCHAR,
              schedule_index INTEGER, schedule VARCHAR, tariff_item VARCHAR, position INTEGER)""")
    if schedule_rows:
        db.sql(f"INSERT INTO gazette_schedule_items {sql_table(list('abcde'), schedule_rows)}")
    db.sql("CREATE TABLE cbp_energy_codes (list_name VARCHAR, hts_code VARCHAR, first_row INTEGER)")
    if cbp_rows:
        db.sql(f"INSERT INTO cbp_energy_codes {sql_table(list('abc'), cbp_rows)}")
    return db


def measure(*lists, documents=()):
    return Measure(
        "m",
        reg.US,
        "An Act",
        "Section X",
        "A measure",
        reg.PRODUCT_LISTS,
        D(2026, 1, 1),
        None,
        "25%",
        "",
        documents,
        lists,
    )


def spells(db, *lists):
    transformer = TariffProductSpells(RELEASES, [measure(*lists)])
    transformer.transform(db).create(transformer.name)
    rows = db.sql("""SELECT list_id, code, from_date, to_date, rate_pct, from_basis, to_basis,
                            added_by, removed_by
                     FROM tariff_product_spells ORDER BY list_id, code, from_date""").fetchall()
    return rows, {c.name.split(": ", 1)[1]: c.passed for c in transformer.checks(db)}


def test_chapter_99_list_changes_are_dated_to_the_registry_changes():
    # list appears in r2 (effective 2026-02-15), gains a code in r3 (no Change: release date),
    # loses one in r4 (Change on 2026-07-03, matched though after the release's start)
    hts = [
        (D(2026, 3, 1), "L", "1111.11.11"),
        (D(2026, 3, 1), "L", "2222.22.22"),
        (D(2026, 5, 1), "L", "1111.11.11"),
        (D(2026, 5, 1), "L", "2222.22.22"),
        (D(2026, 5, 1), "L", "3333.33.33"),
        (D(2026, 7, 1), "L", "1111.11.11"),
        (D(2026, 7, 1), "L", "3333.33.33"),
    ]
    product_list = ProductList(
        "L",
        "A list",
        HtsList("L"),
        D(2026, 2, 15),
        None,
        (
            RatePeriod(D(2026, 2, 15), D(2026, 5, 31), 25, "doc-a"),
            RatePeriod(D(2026, 6, 1), None, 50, "doc-b"),
        ),
        "doc-a",
        changes=(Change(D(2026, 7, 3), "doc-c"),),
    )
    rows, checks = spells(inputs(hts), product_list)
    assert rows == [
        (
            "L",
            "1111.11.11",
            D(2026, 2, 15),
            D(2026, 5, 31),
            25,
            "legal_effective",
            "rate_change",
            "doc-a",
            None,
        ),
        ("L", "1111.11.11", D(2026, 6, 1), None, 50, "rate_change", None, "doc-b", None),
        (
            "L",
            "2222.22.22",
            D(2026, 2, 15),
            D(2026, 5, 31),
            25,
            "legal_effective",
            "rate_change",
            "doc-a",
            None,
        ),
        (
            "L",
            "2222.22.22",
            D(2026, 6, 1),
            D(2026, 7, 2),
            50,
            "rate_change",
            "legal_effective",
            "doc-b",
            "doc-c",
        ),
        (
            "L",
            "3333.33.33",
            D(2026, 5, 1),
            D(2026, 5, 31),
            25,
            "hts_release:r3",
            "rate_change",
            None,
            None,
        ),
        ("L", "3333.33.33", D(2026, 6, 1), None, 50, "rate_change", None, "doc-b", None),
    ]
    assert all(checks.values()), checks


def test_a_list_missing_from_a_release_while_in_force_fails_the_check():
    hts = [(D(2026, 1, 1), "L", "1111.11.11"), (D(2026, 5, 1), "L", "1111.11.11")]  # r2 lost it
    product_list = ProductList(
        "L",
        "A list",
        HtsList("L"),
        D(2026, 1, 1),
        None,
        (RatePeriod(D(2026, 1, 1), None, 25, "doc-a"),),
        "doc-a",
    )
    _, checks = spells(inputs(hts), product_list)
    assert not checks["every Chapter 99 list is found in every release while in force"]


def test_gazette_schedule_minus_another_exclusions_and_removals():
    schedule_rows = [
        ("SOR/1", 1, "1", "0101.11.00", 1),
        ("SOR/1", 1, "1", "0202.22.00", 2),
        ("SOR/1", 1, "1", "8903.10.00", 3),
        ("SOR/1", 1, "1", "9804.30.00", 4),
        ("SOR/2", 1, "1", "", 1),  # an empty wrapper schedule is skipped
        ("SOR/2", 2, "1", "0202.22.00", 1),
    ]
    goods = ProductList(
        "G",
        "Goods",
        GazetteSchedule("SOR/1", "1", minus=(("SOR/2", "1"),)),
        D(2026, 1, 1),
        D(2026, 12, 31),
        (RatePeriod(D(2026, 1, 1), D(2026, 12, 31), 10, "SOR/1"),),
        "SOR/1",
        removals=(Removal(D(2026, 4, 30), ("8903.10.00",), "SOR/3"),),
    )
    special = ProductList(
        "S",
        "98/99",
        GazetteSchedule("SOR/1", "1", chapters=reg.SPECIAL),
        D(2026, 1, 1),
        None,
        (RatePeriod(D(2026, 1, 1), None, None, "SOR/1"),),
        "SOR/1",
    )
    rows, checks = spells(inputs(schedule_rows=schedule_rows), goods, special)
    assert [(r[0], r[1], r[2], r[3], r[8]) for r in rows] == [
        ("G", "0101.11.00", D(2026, 1, 1), D(2026, 12, 31), None),
        ("G", "8903.10.00", D(2026, 1, 1), D(2026, 4, 29), "SOR/3"),
        ("S", "9804.30.00", D(2026, 1, 1), None, None),
    ]
    assert checks["every duty on goods has a rate"]  # 98/99 items may have none


def test_bans_and_written_codes_and_a_list_with_no_products():
    ban = ProductList(
        "B",
        "A ban",
        Written(("2203.00.00",)),
        D(2026, 9, 29),
        None,
        (RatePeriod(D(2026, 9, 29), None, None, "doc"),),
        "doc",
        treatment=BAN,
    )
    empty = ProductList(
        "E",
        "Nothing found",
        HtsList("E"),
        D(2027, 1, 1),
        None,
        (RatePeriod(D(2027, 1, 1), None, 10, "doc"),),
        "doc",
    )
    rows, checks = spells(inputs(), ban, empty)
    assert rows == [
        ("B", "2203.00.00", D(2026, 9, 29), None, None, "legal_effective", None, "doc", None)
    ]
    assert checks["every duty on goods has a rate"]
    assert not checks["every product list in the registry has products"]


def test_measures_and_documents():
    db = inputs()
    db.sql("""CREATE TABLE federal_register_documents AS SELECT '2026-1' AS document_number,
              DATE '2026-01-05' AS publication_date, 'A proclamation' AS title,
              'https://fr/2026-1' AS html_url, '91 FR 1' AS citation""")
    db.sql("""CREATE TABLE gazette_instruments AS SELECT 'SOR/2026-9' AS registration_number,
              DATE '2026-02-04' AS issue_date, 'An order' AS title, 'https://g/9' AS page_url""")
    documents = (
        reg.fr("2026-1", reg.IMPOSED, "Proclamation 1"),
        reg.gazette("SOR/2026-9", reg.AMENDED, "SOR/2026-9"),
        reg.fr("2026-2", reg.ENDED, "Proclamation 2"),
        reg.Document(
            reg.CBP_BULLETIN,
            "123",
            reg.GUIDANCE,
            "CSMS #123",
            "Guidance",
            D(2026, 3, 1),
            "https://cbp/123",
        ),
    )
    measures = [measure(documents=documents)]
    for transformer in (TariffMeasures(measures), TariffMeasureDocuments(measures)):
        transformer.transform(db).create(transformer.name)
    rows = db.sql("""SELECT document_id, title, published, citation, downloaded
                     FROM tariff_measure_documents ORDER BY document_id""").fetchall()
    assert rows == [
        ("123", "Guidance", D(2026, 3, 1), None, None),
        ("2026-1", "A proclamation", D(2026, 1, 5), "91 FR 1", True),
        ("2026-2", None, None, None, False),
        ("SOR/2026-9", "An order", D(2026, 2, 4), None, True),
    ]
    checks = {c.name: c.passed for c in TariffMeasureDocuments(measures).checks(db)}
    assert not checks[
        "tariff_measure_documents: every Federal Register and Gazette document is downloaded"
    ]


def test_the_real_registry_is_consistent():
    ids = [m.measure_id for m in reg.MEASURES]
    assert len(ids) == len(set(ids))
    for m in reg.MEASURES:
        list_ids = [pl.list_id for pl in m.lists]
        assert len(list_ids) == len(set(list_ids)), m.measure_id
        cited = {d.id for d in m.documents}
        for pl in m.lists:
            assert pl.added_by in cited, (m.measure_id, pl.list_id, pl.added_by)
            for period in pl.rates:
                assert period.document in cited, (m.measure_id, pl.list_id, period.document)
            assert pl.rates[0].start == pl.applies_from, (m.measure_id, pl.list_id)
            assert pl.rates[-1].end == pl.applies_to, (m.measure_id, pl.list_id)
            for earlier, later in zip(pl.rates, pl.rates[1:], strict=False):
                assert (later.start - earlier.end).days == 1, (m.measure_id, pl.list_id)
