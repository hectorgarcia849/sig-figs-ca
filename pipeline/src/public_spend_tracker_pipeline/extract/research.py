"""pst research-extract: download every research source into data/research/raw/.

Run it from the repository root with:

    uv run pst research-extract                          every source
    uv run pst research-extract --only federal_register  one or more sources

The sources (settings.RESEARCH_SOURCES):

    statcan_cimt      Statistics Canada's yearly trade files (extract/cimt.py)
    statcan_tables    Statistics Canada data tables, whole: trade by partner
                      (12-10-0011), services trade by country (36-10-0007) and
                      trade by province, product and partner (12-10-0175)
                      (extract/statcan.py, settings.RESEARCH_STATCAN_TABLES)
    federal_register  US trade agencies' and presidential documents (extract/federal_register.py)
    canada_gazette    every Canada Gazette issue, Parts I and II (extract/canada_gazette.py)
    usitc_hts         Chapter 99 of every US tariff schedule release (extract/usitc_hts.py)
    cbp_csms          CBP's Canadian energy lists, as published files (extract/published.py)
    usitc_tariff_database  USITC's annual tariff database, downloaded by hand into
                      data/research/manual/ (extract/usitc_tariff_database.py)

At the end of every run it says what should be downloaded by hand again, if
anything (the tariff database: a new file each month, and the previous three
years after USITC's June revision).

A failure in one source does not stop the others. Every source keeps track of
what it holds, so a run only downloads what is new, and an interrupted run
can simply be started again.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import httpx

from public_spend_tracker_pipeline.common.http_client import open_client
from public_spend_tracker_pipeline.common.logs import start_logging, stop_logging
from public_spend_tracker_pipeline.common.paths import new_build_id, research_root
from public_spend_tracker_pipeline.common.settings import (
    CANADA_GAZETTE_SOURCE,
    CBP_ENERGY_LISTS,
    CBP_SOURCE,
    CIMT_SOURCE,
    DATA_ROOT,
    FEDERAL_REGISTER_SOURCE,
    RESEARCH_SOURCES,
    RESEARCH_STATCAN_TABLES,
    STATCAN_RESEARCH_SOURCE,
    USITC_HTS_SOURCE,
    USITC_TARIFF_DATABASE_SOURCE,
)
from public_spend_tracker_pipeline.extract import cimt, published, statcan
from public_spend_tracker_pipeline.extract.canada_gazette import extract_canada_gazette
from public_spend_tracker_pipeline.extract.federal_register import extract_federal_register
from public_spend_tracker_pipeline.extract.files import ExtractError, ExtractResult
from public_spend_tracker_pipeline.extract.usitc_hts import extract_usitc_hts
from public_spend_tracker_pipeline.extract.usitc_tariff_database import (
    extract_tariff_database,
    reminders,
)

log = logging.getLogger(__name__)

SUCCESS = 0
FAILURE = 1


def _run_source(
    client: httpx.Client, source: str, root: Path, run_id: str, accessed: date | None = None
) -> list[ExtractResult]:
    """Download one research source. Results for every file, batch or release it touched."""
    if source == CIMT_SOURCE:
        return cimt.extract_all(client, root=root)
    if source == STATCAN_RESEARCH_SOURCE:
        return statcan.extract_all(client, RESEARCH_STATCAN_TABLES, data_root=root)
    if source == FEDERAL_REGISTER_SOURCE:
        result = extract_federal_register(client, root, run_id=run_id)
    elif source == CANADA_GAZETTE_SOURCE:
        result = extract_canada_gazette(client, root, run_id=run_id)
    elif source == USITC_HTS_SOURCE:
        return extract_usitc_hts(client, root)
    elif source == CBP_SOURCE:
        return published.extract_all(client, CBP_ENERGY_LISTS, root)
    elif source == USITC_TARIFF_DATABASE_SOURCE:
        return extract_tariff_database(root, accessed)
    else:
        raise ValueError(f"unknown research source {source!r}; choose from {RESEARCH_SOURCES}")
    log.info(result.describe())
    return [result]


def run_research_extract(
    data_root: Path = DATA_ROOT, only: Sequence[str] | None = None, accessed: date | None = None
) -> int:
    """Download every research source (or only the ones named). Returns 1 if anything failed.

    accessed  The day the hand-downloaded files were downloaded, if not today.
    """
    run_id = new_build_id()
    log_path = start_logging("research-extract", run_id, data_root)
    root = research_root(data_root)
    results: list[ExtractResult] = []
    try:
        with open_client() as client:
            for source in only or RESEARCH_SOURCES:
                log.info(f"--- {source}")
                try:
                    results += _run_source(client, source, root, run_id, accessed)
                except (ExtractError, httpx.HTTPError) as error:
                    results.append(ExtractResult(source, "failed", message=str(error)))
                    log.error(f"{source}: FAILED - {error}")
        for note in reminders(root):
            log.warning(f"REMINDER {note}")
        failed = [result for result in results if result.status == "failed"]
        if failed:
            log.error(f"{len(failed)} of {len(results)} downloads failed. Log: {log_path}")
            return FAILURE
        return SUCCESS
    finally:
        stop_logging()
