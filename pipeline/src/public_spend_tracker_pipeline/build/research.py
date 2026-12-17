"""The research build: Statistics Canada trade data (CIMT), checked, for the owner's research.

Run it from the repository root with:

    uv run pst research-extract     download new or changed yearly files
    uv run pst research-build       build the research database from them

It is a build like the site's (build/run.py): every download is staged and
checked, the model datasets are built in the order their inputs need and
checked, and only if every check passes is anything saved, with a build
manifest. It differs in three ways:

    Its data folder is data/research/ (paths.research_root), with the same
        raw/staged/model/serving folders inside, so nothing here can reach the
        site's builds, approval, export or API.
    Its database is research.duckdb, with the model tables and no views.
    Its model step works in a database file, not in memory: the trade data
        is about 100 million rows.

What it builds (see transform/staged_cimt.py and transform/model_cimt.py):

    staged  cimt_<flow>_<year>      every row of each year's file, per release
            cimt_<flow>_names       the code names, from the newest year's file
    model   imports_monthly, domestic_exports_monthly
            import_codes_monthly, domestic_export_codes_monthly
            code_continuity

and, from the trade documents, when they have been downloaded (see
transform/staged_trade.py and transform/model_trade_documents.py):

    staged  hts_chapter_99_lists    each tariff schedule release's Chapter 99 lists
            cbp_<list>              each of CBP's Canadian energy lists
    model   hts_list_codes, cbp_energy_codes
            federal_register_documents
            gazette_instruments, gazette_schedule_items
            tariff_measures, tariff_measure_documents, tariff_product_spells
                (once every trade source is downloaded: they join the measure
                registry, common/tariff_measures.py, to all of them)

and, from the Statistics Canada tables downloaded whole, when they have been
downloaded (see settings.RESEARCH_STATCAN_TABLES, transform/staged_statcan.py
and transform/model_statcan_trade.py):

    staged  trade_by_partner_monthly          12-10-0011, each release
            services_trade_by_country_annual  36-10-0007, each release
            trade_by_province_monthly         12-10-0175, each release
    model   partner_trade_monthly, services_trade_annual, provincial_trade_monthly

and, from the USITC tariff database files downloaded by hand (see
transform/tariff_database.py):

    staged  tariff_database_<year>  each year's file, per release
    model   tariff_base_rates, tariff_database_citations

Reading the tariff schedule PDFs is slow, so their text is kept in
data/research/cache/ and read from there by later builds.

Which downloads it reads, which staged datasets they make and which model
datasets it builds are listed in registry.py. Sources not downloaded yet are
left out, and so are the model datasets that need them; only the CIMT files
must be there (all but the current year's).

"pst lineage --research" draws the newest research build, as for the site's.
"""

from __future__ import annotations

import logging
from pathlib import Path

from public_spend_tracker_pipeline.build.run import (
    BuildError,
    find_downloads,
    run_build,
    transformers_for,
)
from public_spend_tracker_pipeline.common.logs import start_logging, stop_logging
from public_spend_tracker_pipeline.common.paths import (
    RESEARCH_DATABASE_FILE_NAME,
    new_build_id,
    research_root,
)
from public_spend_tracker_pipeline.common.settings import DATA_ROOT
from public_spend_tracker_pipeline.registry import RESEARCH

log = logging.getLogger(__name__)


def build_research(data_root: Path = DATA_ROOT) -> int:
    """Build the research database from everything downloaded. Returns 0 if it worked, else 1."""
    build_id = new_build_id()
    log_path = start_logging("research-build", build_id, data_root)
    root = research_root(data_root)
    try:
        found = find_downloads(RESEARCH, root)
        staged, model = transformers_for(RESEARCH, found, root)
        run_build(
            staged,
            model,
            found.used(),
            build_id,
            data_root=root,
            database_file_name=RESEARCH_DATABASE_FILE_NAME,
            work_on_disk=True,
        )
    except BuildError as error:
        log.error(f"Research build {build_id} stopped: {error}")
        log.error(f"Nothing was saved. Log: {log_path}")
        return 1
    except Exception:
        log.exception(f"Research build {build_id} stopped by an unexpected error")
        log.error(f"Nothing was saved. Log: {log_path}")
        return 1
    finally:
        stop_logging()
    return 0
