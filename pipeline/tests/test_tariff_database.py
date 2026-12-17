"""Tests for reading USITC tariff database files and the ad valorem rate read from the text."""

from datetime import date

import duckdb
from fakes import fake_release

from public_spend_tracker_pipeline.common.settings import usitc_tariff_database_file
from public_spend_tracker_pipeline.extract.usitc_tariff_database import citation
from public_spend_tracker_pipeline.transform.tariff_database import (
    COLUMNS,
    StagedTariffDatabase,
    read_tariff_file,
)

PIPE = (
    "hts8|brief_description|mfn_text_rate|mfn_ad_val_rate|begin_effect_date|end_effective_date\n"
    "7324100|Sinks|3.4%|0.03|1/1/2016 0:00:00|12/31/2016 0:00:00\n"
    "99038801|Chapter 99|The duty provided + 25%|9999.999999|9/24/2018|12/31/2018\n"
)
COMMA_CP1252 = (
    "HTS8,brief_description,mfn_text_rate,mfn_ad_val_rate,begin_effect_date,end_effective_date\n"
    '01011000,"Caf\xe9, live",Free,0,07/01/2026,12/31/2026\n'
    "02011000,Beef,1.9 cents/kg,0,07/01/2026,12/31/2026\n"
).encode("cp1252")


def test_both_layouts_are_read_the_same_way():
    pipe = read_tariff_file(PIPE.encode(), "pipe")
    at = {c: i for i, c in enumerate(COLUMNS)}
    assert pipe[0][at["hts8"]] == "07324100"
    assert pipe[0][at["begin_effect_date"]] == "2016-01-01"
    assert pipe[1][at["mfn_ad_val_rate"]] == ""  # written only in words
    comma = read_tariff_file(COMMA_CP1252, "comma")
    assert comma[0][at["brief_description"]] == "Caf\xe9, live"
    assert comma[0][at["end_effective_date"]] == "2026-12-31"


def test_ad_valorem_rate_comes_from_the_text(tmp_path):
    source_file = usitc_tariff_database_file(2016)
    manifest = {"release": "2026-11-28", "files": [{"name": "data.txt"}]}
    folder = fake_release(source_file.source, source_file.name, "2026-11-28", tmp_path,
                          {"data.txt": PIPE}, manifest)  # fmt: skip
    db = duckdb.connect()
    staged = StagedTariffDatabase(2016, folder)
    staged.transform(db).create(staged.name)
    rows = db.sql(
        "SELECT hts8, mfn_ad_val_rate, mfn_ad_valorem_pct FROM tariff_database_2016 ORDER BY 1"
    ).fetchall()
    assert rows == [("07324100", 0.03, 3.4), ("99038801", None, None)]


def test_citation_names_the_download_day():
    text = citation(date(2026, 11, 28))
    assert "accessed via DataWeb (https://dataweb.usitc.gov/) on November 28, 2026." in text
