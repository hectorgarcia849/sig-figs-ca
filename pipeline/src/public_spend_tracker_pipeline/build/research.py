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

"pst lineage --research" draws the newest research build, as for the site's.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

from public_spend_tracker_pipeline.build.run import BuildError, latest_releases, run_build
from public_spend_tracker_pipeline.common.logs import start_logging, stop_logging
from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    RESEARCH_DATABASE_FILE_NAME,
    complete_batches,
    complete_releases,
    new_build_id,
    raw_batch_folder,
    raw_release_folder,
    raw_table_folder,
    research_root,
)
from public_spend_tracker_pipeline.common.settings import (
    CANADA_GAZETTE_ISSUES,
    CBP_ENERGY_LISTS,
    CIMT_FLOWS,
    DATA_ROOT,
    FEDERAL_REGISTER_DOCUMENTS,
    RESEARCH_STATCAN_TABLES,
    USITC_HTS_CHAPTER_99,
    USITC_TARIFF_DATABASE_FIRST_YEAR,
    DocumentSource,
    PublishedFile,
    StatCanTable,
    cimt_files,
    cimt_flow_of,
    usitc_tariff_database_file,
)
from public_spend_tracker_pipeline.extract import statcan
from public_spend_tracker_pipeline.transform.base import Transformer
from public_spend_tracker_pipeline.transform.model_cimt import (
    CodeContinuity,
    CodesMonthly,
    TradeMonthly,
)
from public_spend_tracker_pipeline.transform.model_statcan_trade import (
    statcan_trade_model_transformers,
)
from public_spend_tracker_pipeline.transform.model_tariffs import (
    TariffMeasureDocuments,
    TariffMeasures,
    TariffProductSpells,
)
from public_spend_tracker_pipeline.transform.model_trade_documents import (
    FederalRegisterDocuments,
    GazetteInstruments,
    GazetteScheduleItems,
)
from public_spend_tracker_pipeline.transform.staged_cimt import StagedCimtNames, StagedCimtTrade
from public_spend_tracker_pipeline.transform.staged_statcan import StagedStatCanTable
from public_spend_tracker_pipeline.transform.staged_trade import (
    CbpEnergyCodes,
    HtsListCodes,
    StagedCbpEnergyList,
    StagedHtsChapter99Lists,
)
from public_spend_tracker_pipeline.transform.tariff_database import (
    StagedTariffDatabase,
    TariffBaseRates,
    TariffDatabaseCitations,
)

log = logging.getLogger(__name__)

CimtReleases = dict[PublishedFile, list[Path]]


def find_cimt_releases(root: Path) -> CimtReleases:
    """Every complete download of every CIMT file, oldest first.

    A year with no download stops the build, except the current year, whose
    file may not be published yet.
    """
    files = cimt_files()
    newest_year = max(cimt_flow_of(source_file)[1] for source_file in files)
    releases: CimtReleases = {}
    for source_file in files:
        folder = raw_table_folder(source_file.source, source_file.name, root)
        dates = complete_releases(folder)
        if not dates:
            if cimt_flow_of(source_file)[1] == newest_year:
                continue
            raise BuildError(
                f"No complete download of {source_file.name} in {folder}. "
                'Run "pst research-extract" first.'
            )
        releases[source_file] = [
            raw_release_folder(source_file.source, source_file.name, day, root) for day in dates
        ]
    return releases


def research_staged_transformers(releases: CimtReleases) -> list[Transformer]:
    """A trade dataset per release of every file, plus names from each flow's newest year."""
    staged: list[Transformer] = [
        StagedCimtTrade(source_file, folder)
        for source_file, folders in releases.items()
        for folder in folders
    ]
    for flow in CIMT_FLOWS:
        of_flow = [f for f in releases if cimt_flow_of(f)[0] == flow]
        if of_flow:
            newest = max(of_flow, key=lambda f: cimt_flow_of(f)[1])
            staged += [StagedCimtNames(newest, folder) for folder in releases[newest]]
    return staged


def research_model_transformers(releases: CimtReleases | None = None) -> list[Transformer]:
    """The CIMT model transformers, reading the year files downloaded (all, if not given)."""
    files = list(releases) if releases is not None else list(cimt_files())
    model: list[Transformer] = []
    for flow in CIMT_FLOWS:
        year_files = [f.name for f in files if cimt_flow_of(f)[0] == flow]
        model += [TradeMonthly(flow, year_files), CodesMonthly(flow)]
    model.append(CodeContinuity(CIMT_FLOWS))
    return model


def every_research_model_transformer() -> list[Transformer]:
    """Every research model transformer, whatever has been downloaded.

    The lineage page uses this to find each research model's code and columns.
    """
    return [
        *research_model_transformers(),
        *statcan_trade_model_transformers(),
        HtsListCodes(),
        CbpEnergyCodes(),
        FederalRegisterDocuments(),
        GazetteInstruments(),
        GazetteScheduleItems(),
        TariffMeasures(),
        TariffMeasureDocuments(),
        TariffProductSpells(),
        TariffBaseRates(),
        TariffDatabaseCitations(),
    ]


StatCanReleases = dict[StatCanTable, list[Path]]


def find_statcan_releases(root: Path) -> StatCanReleases:
    """Every complete download of each research Statistics Canada table, oldest first.

    Tables not downloaded yet are left out (the build goes ahead without them).
    """
    found: StatCanReleases = {}
    for table in RESEARCH_STATCAN_TABLES:
        dates = complete_releases(raw_table_folder(statcan.SOURCE_NAME, table.product_id, root))
        if dates:
            found[table] = [
                raw_release_folder(statcan.SOURCE_NAME, table.product_id, day, root)
                for day in dates
            ]
    return found


def statcan_transformers(
    releases: StatCanReleases,
) -> tuple[list[Transformer], list[Transformer]]:
    """The staged datasets (one per table and release) and the model datasets they feed."""
    staged: list[Transformer] = [
        StagedStatCanTable(table, folder)
        for table, folders in releases.items()
        for folder in folders
    ]
    return staged, statcan_trade_model_transformers({table.name for table in releases})


TradeReleases = dict[PublishedFile, list[Path]]
TariffDatabaseReleases = dict[int, list[Path]]


def find_tariff_database_releases(root: Path) -> TariffDatabaseReleases:
    """Every stored release of every year's USITC tariff database file, by year, oldest first."""
    found: TariffDatabaseReleases = {}
    for year in range(USITC_TARIFF_DATABASE_FIRST_YEAR, date.today().year + 1):
        source_file = usitc_tariff_database_file(year)
        dates = complete_releases(raw_table_folder(source_file.source, source_file.name, root))
        if dates:
            found[year] = [
                raw_release_folder(source_file.source, source_file.name, day, root) for day in dates
            ]
    return found


def tariff_database_transformers(
    releases: TariffDatabaseReleases,
) -> tuple[list[Transformer], list[Transformer]]:
    """The staged datasets (one per year and release) and model datasets of the tariff database."""
    staged: list[Transformer] = [
        StagedTariffDatabase(year, folder)
        for year, folders in releases.items()
        for folder in folders
    ]
    if not releases:
        return staged, []
    newest = [(year, folders[-1]) for year, folders in releases.items()]
    return staged, [TariffBaseRates(list(releases)), TariffDatabaseCitations(newest)]


TradeBatches = dict[DocumentSource, list[Path]]


def find_trade_releases(root: Path) -> TradeReleases:
    """The tariff schedule's Chapter 99 releases and CBP's energy lists downloaded so far.

    Sources not downloaded yet are left out (the build goes ahead without them).
    """
    found: TradeReleases = {}
    for source_file in (USITC_HTS_CHAPTER_99, *CBP_ENERGY_LISTS):
        dates = complete_releases(raw_table_folder(source_file.source, source_file.name, root))
        if dates:
            found[source_file] = [
                raw_release_folder(source_file.source, source_file.name, day, root) for day in dates
            ]
    return found


def find_trade_batches(root: Path) -> TradeBatches:
    """The Federal Register's and the Canada Gazette's batches downloaded so far."""
    found: TradeBatches = {}
    for source in (FEDERAL_REGISTER_DOCUMENTS, CANADA_GAZETTE_ISSUES):
        batches = complete_batches(raw_table_folder(source.name, source.table, root))
        if batches:
            found[source] = [raw_batch_folder(source.name, source.table, b, root) for b in batches]
    return found


def trade_staged_transformers(releases: TradeReleases, root: Path) -> list[Transformer]:
    """A list dataset per tariff schedule release, and one per CBP list release."""
    staged: list[Transformer] = []
    for source_file, folders in releases.items():
        if source_file == USITC_HTS_CHAPTER_99:
            staged += [StagedHtsChapter99Lists(folder, root) for folder in folders]
        else:
            staged += [StagedCbpEnergyList(source_file, folder) for folder in folders]
    return staged


def trade_model_transformers(releases: TradeReleases, batches: TradeBatches) -> list[Transformer]:
    """The trade model datasets for the sources that have been downloaded."""
    model: list[Transformer] = []
    if USITC_HTS_CHAPTER_99 in releases:
        model.append(HtsListCodes())
    cbp = [source_file.name for source_file in releases if source_file in CBP_ENERGY_LISTS]
    if cbp:
        model.append(CbpEnergyCodes(cbp))
    if FEDERAL_REGISTER_DOCUMENTS in batches:
        model.append(FederalRegisterDocuments(batches[FEDERAL_REGISTER_DOCUMENTS]))
    if CANADA_GAZETTE_ISSUES in batches:
        folders = batches[CANADA_GAZETTE_ISSUES]
        model += [GazetteInstruments(folders), GazetteScheduleItems(folders)]
    # The tariff tables need every trade source (they join the registry to all of them).
    every_source = len(cbp) == len(CBP_ENERGY_LISTS) and USITC_HTS_CHAPTER_99 in releases
    if every_source and FEDERAL_REGISTER_DOCUMENTS in batches and CANADA_GAZETTE_ISSUES in batches:
        model += [
            TariffMeasures(),
            TariffMeasureDocuments(),
            TariffProductSpells(hts_release_names(releases[USITC_HTS_CHAPTER_99])),
        ]
    return model


def hts_release_names(folders: list[Path]) -> list[tuple[date, str]]:
    """Each tariff schedule release's start date and USITC name, from its manifest."""
    found = []
    for folder in folders:
        manifest = json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
        found.append((date.fromisoformat(manifest["release"]), manifest["hts_release"]))
    return found


def build_research(data_root: Path = DATA_ROOT) -> int:
    """Build the research database from everything downloaded. Returns 0 if it worked, else 1."""
    build_id = new_build_id()
    log_path = start_logging("research-build", build_id, data_root)
    root = research_root(data_root)
    try:
        releases = find_cimt_releases(root)
        trade_releases = find_trade_releases(root)
        trade_batches = find_trade_batches(root)
        tariff_database = find_tariff_database_releases(root)
        database_staged, database_model = tariff_database_transformers(tariff_database)
        statcan_releases = find_statcan_releases(root)
        statcan_staged, statcan_model = statcan_transformers(statcan_releases)
        run_build(
            research_staged_transformers(releases)
            + statcan_staged
            + trade_staged_transformers(trade_releases, root)
            + database_staged,
            research_model_transformers(releases)
            + statcan_model
            + trade_model_transformers(trade_releases, trade_batches)
            + database_model,
            [
                *latest_releases(releases),
                *latest_releases(statcan_releases),
                *latest_releases(trade_releases),
                *latest_releases(trade_batches),
                *[
                    (usitc_tariff_database_file(year), folders[-1])
                    for year, folders in tariff_database.items()
                ],
            ],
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
