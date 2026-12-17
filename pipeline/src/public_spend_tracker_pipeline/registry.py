"""The source registry: every table and file we download, written down once.

Every command that needs to know what we download reads it from here:

    pst extract, pst research-extract   which downloads to run (and --only's choices)
    pst build, pst research-build       which downloads to look for, which staged
                                        datasets they make, which model datasets to build
    pst update                          which downloads may need a new build
    pst status                          which downloads to list
    pst lineage                         where each box on the page comes from

Two levels:

    Source       one table or file we download: what it is (its entry in
                 settings), where its downloads are kept, how the build
                 manifest names it, and whether a build must have it.
    SourceGroup  the sources one downloader fetches together, e.g. every
                 Statistics Canada table of a build. "pst research-extract
                 --only" names groups. A group also says which staged datasets
                 its downloads make.

And for each build, one function lists every model dataset (site_models,
research_models). A model dataset says which datasets it reads (inputs) and
which download groups it needs (reads); the research build leaves out any
model whose needs were not downloaded, the site build needs them all.

To add a Statistics Canada table, add it to settings.STATCAN_TABLES or
settings.RESEARCH_STATCAN_TABLES: its group picks it up. To add a model
dataset, add it to its build's function below.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx

from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    complete_batches,
    complete_releases,
    raw_batch_folder,
    raw_release_folder,
    raw_table_folder,
)
from public_spend_tracker_pipeline.common.settings import (
    CANADA_GAZETTE_ISSUES,
    CANADA_GAZETTE_SOURCE,
    CBP_ENERGY_LISTS,
    CBP_SOURCE,
    CIMT_FLOWS,
    CIMT_SOURCE,
    ELECTIONS_FILES,
    ELECTIONS_SOURCE,
    FEDERAL_REGISTER_DOCUMENTS,
    FEDERAL_REGISTER_SOURCE,
    LAND_OUTLINE_FILE,
    NEWS_SOURCES,
    NRCAN_SOURCE,
    RESEARCH_STATCAN_TABLES,
    STATCAN_RESEARCH_SOURCE,
    STATCAN_TABLES,
    USITC_HTS_CHAPTER_99,
    USITC_HTS_SOURCE,
    USITC_TARIFF_DATABASE_FIRST_YEAR,
    USITC_TARIFF_DATABASE_SOURCE,
    DocumentSource,
    NewsSource,
    PublishedFile,
    StatCanTable,
    cimt_files,
    cimt_flow_of,
    usitc_tariff_database_file,
)
from public_spend_tracker_pipeline.extract import cimt, news, published, statcan
from public_spend_tracker_pipeline.extract.canada_gazette import extract_canada_gazette
from public_spend_tracker_pipeline.extract.federal_register import extract_federal_register
from public_spend_tracker_pipeline.extract.files import ExtractResult, file_sha256
from public_spend_tracker_pipeline.extract.news import NEWS_TABLE
from public_spend_tracker_pipeline.extract.usitc_hts import extract_usitc_hts
from public_spend_tracker_pipeline.extract.usitc_tariff_database import extract_tariff_database
from public_spend_tracker_pipeline.transform.base import Transformer
from public_spend_tracker_pipeline.transform.model_cimt import (
    CodeContinuity,
    CodesMonthly,
    TradeMonthly,
)
from public_spend_tracker_pipeline.transform.model_context import Context
from public_spend_tracker_pipeline.transform.model_elections import (
    ElectionCandidates,
    ElectionDistricts,
    Elections,
    Parties,
    Ridings,
)
from public_spend_tracker_pipeline.transform.model_news import NewsItems
from public_spend_tracker_pipeline.transform.model_reference import Functions, Jurisdictions
from public_spend_tracker_pipeline.transform.model_sources import Sources, table_number
from public_spend_tracker_pipeline.transform.model_spending import MunicipalTransfers, Spending
from public_spend_tracker_pipeline.transform.model_statcan_trade import (
    PartnerTradeMonthly,
    ProvincialTradeMonthly,
    ServicesTradeAnnual,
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
from public_spend_tracker_pipeline.transform.staged_elections import staged_elections_transformer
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

# The two builds. Each has its own data folder, commands and database.
SITE = "site"
RESEARCH = "research"

# How a source's downloads are kept, which also says how its download
# manifest gives the release: a Statistics Canada table's release time, a
# published file's release day, or a batch's ID.
STATCAN_TABLE = "statcan_table"
PUBLISHED_FILE = "published_file"
BATCHES = "batches"

# The command that downloads each build's sources, for "run it first" messages.
DOWNLOAD_COMMANDS = {SITE: "pst extract", RESEARCH: "pst research-extract"}


# --- Sources ----------------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    """One table or file we download.

    name           How the build manifest, pst status and the lineage page name
                   it, e.g. "cofog_consolidated". Unique within a build.
    item           Its entry in settings, which says what it is: a StatCanTable,
                   PublishedFile, NewsSource or DocumentSource.
    kind           STATCAN_TABLE, PUBLISHED_FILE or BATCHES (see above).
    source_folder  Where its downloads are kept: raw/source=<source_folder>/
    table_folder   table=<table_folder>/ inside it.
    source_id      Our ID for it in the build manifest and the sources dataset.
    label          The first column of "pst status": a table number or publisher.
    languages      For batches: the languages the build manifest lists.
    required       Whether a build stops if it has never been downloaded (in an
                   optional group: whether the group counts as complete without it).
    """

    name: str
    item: StatCanTable | PublishedFile | NewsSource | DocumentSource
    kind: str
    source_folder: str
    table_folder: str
    source_id: str
    label: str
    languages: str = "en"
    required: bool = True

    def table_path(self, data_root: Path) -> Path:
        """The folder holding every download of it."""
        return raw_table_folder(self.source_folder, self.table_folder, data_root)

    def downloads(self, data_root: Path) -> list[Path]:
        """The folders of its complete downloads (releases or batches), oldest first."""
        return [self.download_folder(i, data_root) for i in self.download_ids(data_root)]

    def download_ids(self, data_root: Path) -> list[str]:
        """Its complete downloads, oldest first: release days ("2025-11-27") or batch IDs."""
        folder = self.table_path(data_root)
        if self.kind == BATCHES:
            return complete_batches(folder)
        return [release.isoformat() for release in complete_releases(folder)]

    def download_folder(self, download_id: str, data_root: Path) -> Path:
        """The folder of one download, by its release day or batch ID."""
        if self.kind == BATCHES:
            return raw_batch_folder(self.source_folder, self.table_folder, download_id, data_root)
        release = date.fromisoformat(download_id)
        return raw_release_folder(self.source_folder, self.table_folder, release, data_root)

    def manifest_entry(self, folder: Path) -> dict:
        """How the build manifest records the download a build used, from its download manifest.

        For a batched source, the release is the newest batch, and the file
        listed is that batch's manifest (which lists every page's or
        document's fingerprint).
        """
        manifest_file = folder / MANIFEST_FILE_NAME
        download = json.loads(manifest_file.read_text(encoding="utf-8"))
        if self.kind == BATCHES:
            release = download["batch"]
            files = [
                {
                    "name": MANIFEST_FILE_NAME,
                    "language": self.languages,
                    "sha256": file_sha256(manifest_file),
                }
            ]
        else:
            release_key = "release_time" if self.kind == STATCAN_TABLE else "release"
            release = download[release_key][:10]
            files = [
                {"name": file["name"], "language": file["language"], "sha256": file["sha256"]}
                for file in download["files"]
            ]
        return {
            "source_id": self.source_id,
            "table_name": self.name,
            "release": release,
            "fetched_at": download["fetched_at"],
            "files": files,
        }


def statcan_source(table: StatCanTable, required: bool = True) -> Source:
    """A Statistics Canada table, downloaded whole."""
    return Source(
        name=table.name,
        item=table,
        kind=STATCAN_TABLE,
        source_folder=statcan.SOURCE_NAME,
        table_folder=table.product_id,
        source_id=f"statcan-{table.product_id}",
        label=table_number(table.product_id),
        required=required,
    )


def file_source(source_file: PublishedFile, required: bool = True) -> Source:
    """A file published at a fixed address."""
    return Source(
        name=source_file.name,
        item=source_file,
        kind=PUBLISHED_FILE,
        source_folder=source_file.source,
        table_folder=source_file.name,
        source_id=source_file.source_id,
        label=source_file.source,
        required=required,
    )


def news_source(source: NewsSource) -> Source:
    """A news source, downloaded in batches."""
    return Source(
        name=source.name,
        item=source,
        kind=BATCHES,
        source_folder=source.name,
        table_folder=NEWS_TABLE,
        source_id=source.name,
        label=source.name,
        languages=",".join(source.languages),
    )


def document_source(source: DocumentSource) -> Source:
    """A source of many documents, downloaded in batches. The manifest names it by its table."""
    return Source(
        name=source.table,
        item=source,
        kind=BATCHES,
        source_folder=source.name,
        table_folder=source.table,
        source_id=source.name,
        label=source.name,
    )


# --- What a build found -----------------------------------------------------------


@dataclass(frozen=True)
class Downloads:
    """What a build found on disk: each group's sources with their downloads, oldest first.

    found       Only sources with at least one complete download are listed.
    incomplete  Optional groups with some of their required sources missing.
    """

    found: dict[str, dict[Source, list[Path]]]
    incomplete: frozenset[str] = frozenset()

    def has(self, group: str) -> bool:
        """Whether anything of a group was downloaded."""
        return bool(self.found.get(group))

    def complete(self, group: str) -> bool:
        """Whether a group was downloaded, with every source it must have."""
        return self.has(group) and group not in self.incomplete

    def of(self, group: str) -> dict[Source, list[Path]]:
        """A group's sources with their download folders, oldest first."""
        return self.found.get(group, {})

    def names(self, group: str) -> list[str]:
        """The names of a group's downloaded sources."""
        return [source.name for source in self.of(group)]

    def items(self, group: str) -> list[tuple]:
        """Each downloaded source's settings entry with its download folders, oldest first."""
        return [(source.item, folders) for source, folders in self.of(group).items()]

    def newest(self, group: str) -> list[tuple]:
        """Each downloaded source's settings entry with its newest download folder."""
        return [(source.item, folders[-1]) for source, folders in self.of(group).items()]

    def used(self) -> list[tuple[Source, Path]]:
        """Every downloaded source with its newest download: what the build manifest records."""
        return [
            (source, folders[-1])
            for sources in self.found.values()
            for source, folders in sources.items()
        ]


NOTHING_DOWNLOADED = Downloads({})


# --- Groups -----------------------------------------------------------------------


@dataclass(frozen=True)
class DownloadOptions:
    """What a download run passes to every downloader.

    run_id    The run's ID, which batched downloads name their batches by.
    accessed  The day hand-downloaded files were downloaded, if not today.
    """

    run_id: str
    accessed: date | None = None


Downloader = Callable[[httpx.Client, Path, DownloadOptions], list[ExtractResult]]
StagedMaker = Callable[[dict[Source, list[Path]], Path], list[Transformer]]


def no_staged_datasets(found: dict[Source, list[Path]], data_root: Path) -> list[Transformer]:
    """For groups whose downloads are read directly, by a model dataset or the site export."""
    return []


@dataclass(frozen=True)
class SourceGroup:
    """Sources one downloader fetches together.

    name        What "pst research-extract --only" calls it.
    build       SITE or RESEARCH.
    sources     Its sources.
    download    Downloads every source in the group: (client, data folder, options).
    staged      The staged datasets its downloads make: (each source with its
                download folders, data folder) -> staged transformers.
    on_request  Downloaded only when asked for ("pst extract --news"). A failed
                download is then a warning, not a failure: the next run tries again.
    required    Whether a build stops if one of its required sources was never
                downloaded. An optional group is built from whatever of it was
                downloaded; model datasets that need it (see Transformer.needs)
                are left out unless all its required sources were.
    """

    name: str
    build: str
    sources: tuple[Source, ...]
    download: Downloader
    staged: StagedMaker = no_staged_datasets
    on_request: bool = False
    required: bool = True


def _one_result(result: ExtractResult) -> list[ExtractResult]:
    """Log a downloader's single result, as the others log their own, and list it."""
    log.info(result.describe())
    return [result]


def _staged_statcan(found: dict[Source, list[Path]], data_root: Path) -> list[Transformer]:
    """One staged dataset per downloaded release of each table."""
    return [
        StagedStatCanTable(source.item, folder)
        for source, folders in found.items()
        for folder in folders
    ]


def _staged_elections(found: dict[Source, list[Path]], data_root: Path) -> list[Transformer]:
    """One staged dataset per downloaded release of each Elections Canada file."""
    return [
        staged_elections_transformer(source.item, folder)
        for source, folders in found.items()
        for folder in folders
    ]


def _staged_cimt(found: dict[Source, list[Path]], data_root: Path) -> list[Transformer]:
    """A trade dataset per release of every year's file, plus names from each flow's newest year."""
    staged: list[Transformer] = [
        StagedCimtTrade(source.item, folder)
        for source, folders in found.items()
        for folder in folders
    ]
    for flow in CIMT_FLOWS:
        of_flow = [s for s in found if cimt_flow_of(s.item)[0] == flow]
        if of_flow:
            newest = max(of_flow, key=lambda s: cimt_flow_of(s.item)[1])
            staged += [StagedCimtNames(newest.item, folder) for folder in found[newest]]
    return staged


def _staged_hts(found: dict[Source, list[Path]], data_root: Path) -> list[Transformer]:
    """A lists dataset per tariff schedule release (its text is cached in data_root)."""
    return [
        StagedHtsChapter99Lists(folder, data_root)
        for folders in found.values()
        for folder in folders
    ]


def _staged_cbp(found: dict[Source, list[Path]], data_root: Path) -> list[Transformer]:
    """A dataset per release of each CBP energy list."""
    return [
        StagedCbpEnergyList(source.item, folder)
        for source, folders in found.items()
        for folder in folders
    ]


def _staged_tariff_database(found: dict[Source, list[Path]], data_root: Path) -> list[Transformer]:
    """A dataset per stored release of each year's USITC tariff database file."""
    return [
        StagedTariffDatabase(tariff_database_year(source.name), folder)
        for source, folders in found.items()
        for folder in folders
    ]


def tariff_database_year(name: str) -> int:
    """The year of a USITC tariff database file, from its name: "tariff_database_2016" -> 2016."""
    return int(name.rsplit("_", 1)[1])


def source_groups() -> tuple[SourceGroup, ...]:
    """Every group, the site's then the research build's, in the order they are downloaded.

    A function, not a constant: which years' files exist depends on today's date.
    """
    this_year = date.today().year
    return (
        # --- The site ---
        SourceGroup(
            name="statcan_tables",
            build=SITE,
            sources=tuple(statcan_source(table) for table in STATCAN_TABLES),
            download=lambda client, root, options: statcan.extract_all(client, data_root=root),
            staged=_staged_statcan,
        ),
        SourceGroup(
            name=ELECTIONS_SOURCE,
            build=SITE,
            sources=tuple(file_source(f) for f in ELECTIONS_FILES),
            download=lambda client, root, options: published.extract_all(
                client, ELECTIONS_FILES, root
            ),
            staged=_staged_elections,
        ),
        SourceGroup(
            # Read by the site export (release/riding_map.py), not by the build.
            name=NRCAN_SOURCE,
            build=SITE,
            sources=(file_source(LAND_OUTLINE_FILE),),
            download=lambda client, root, options: published.extract_all(
                client, (LAND_OUTLINE_FILE,), root
            ),
        ),
        SourceGroup(
            name=NEWS_TABLE,
            build=SITE,
            sources=tuple(news_source(source) for source in NEWS_SOURCES),
            download=lambda client, root, options: news.extract_all(
                client, data_root=root, weekly=True
            ),
            on_request=True,
        ),
        # --- The research build ---
        SourceGroup(
            # The current year's file appears a few months into the year.
            name=CIMT_SOURCE,
            build=RESEARCH,
            sources=tuple(
                file_source(f, required=cimt_flow_of(f)[1] != this_year) for f in cimt_files()
            ),
            download=lambda client, root, options: cimt.extract_all(client, root=root),
            staged=_staged_cimt,
        ),
        SourceGroup(
            name=STATCAN_RESEARCH_SOURCE,
            build=RESEARCH,
            sources=tuple(
                statcan_source(table, required=False) for table in RESEARCH_STATCAN_TABLES
            ),
            download=lambda client, root, options: statcan.extract_all(
                client, RESEARCH_STATCAN_TABLES, data_root=root
            ),
            staged=_staged_statcan,
            required=False,
        ),
        SourceGroup(
            name=FEDERAL_REGISTER_SOURCE,
            build=RESEARCH,
            sources=(document_source(FEDERAL_REGISTER_DOCUMENTS),),
            download=lambda client, root, options: _one_result(
                extract_federal_register(client, root, run_id=options.run_id)
            ),
            required=False,
        ),
        SourceGroup(
            name=CANADA_GAZETTE_SOURCE,
            build=RESEARCH,
            sources=(document_source(CANADA_GAZETTE_ISSUES),),
            download=lambda client, root, options: _one_result(
                extract_canada_gazette(client, root, run_id=options.run_id)
            ),
            required=False,
        ),
        SourceGroup(
            name=USITC_HTS_SOURCE,
            build=RESEARCH,
            sources=(file_source(USITC_HTS_CHAPTER_99),),
            download=lambda client, root, options: extract_usitc_hts(client, root),
            staged=_staged_hts,
            required=False,
        ),
        SourceGroup(
            # Tariff product spells need every list: one missing would drop its codes unseen.
            name=CBP_SOURCE,
            build=RESEARCH,
            sources=tuple(file_source(f) for f in CBP_ENERGY_LISTS),
            download=lambda client, root, options: published.extract_all(
                client, CBP_ENERGY_LISTS, root
            ),
            staged=_staged_cbp,
            required=False,
        ),
        SourceGroup(
            # Downloaded by hand into data/research/manual/ (see settings).
            name=USITC_TARIFF_DATABASE_SOURCE,
            build=RESEARCH,
            sources=tuple(
                file_source(usitc_tariff_database_file(year), required=False)
                for year in range(USITC_TARIFF_DATABASE_FIRST_YEAR, this_year + 1)
            ),
            download=lambda client, root, options: extract_tariff_database(root, options.accessed),
            staged=_staged_tariff_database,
            required=False,
        ),
    )


def groups_of(build: str) -> tuple[SourceGroup, ...]:
    """One build's groups, in the order they are downloaded."""
    return tuple(group for group in source_groups() if group.build == build)


def group_names(build: str) -> tuple[str, ...]:
    """The names "pst research-extract --only" can pick from."""
    return tuple(group.name for group in groups_of(build))


def group_named(name: str) -> SourceGroup:
    """The group with this name, in either build."""
    for group in source_groups():
        if group.name == name:
            return group
    raise KeyError(f"no source group is named {name!r}")


def find_source(name: str) -> tuple[SourceGroup, Source] | None:
    """The source with this name, in either build, and its group."""
    for group in source_groups():
        for source in group.sources:
            if source.name == name:
                return group, source
    return None


# --- Model datasets ---------------------------------------------------------------


def site_models(found: Downloads) -> list[Transformer]:
    """Every model dataset of the site's build. The runner works out the order they run in."""
    return [
        Jurisdictions(),
        Functions(),
        Spending(),
        MunicipalTransfers(),
        Context(),
        Elections(),
        Ridings(),
        Parties(),
        ElectionDistricts(),
        ElectionCandidates(),
        NewsItems(found.items(NEWS_TABLE)),
        Sources(
            found.newest("statcan_tables"),
            [*found.newest(ELECTIONS_SOURCE), *found.newest(NRCAN_SOURCE)],
            found.newest(NEWS_TABLE),
        ),
    ]


def research_models(found: Downloads) -> list[Transformer]:
    """Every model dataset of the research build, made from what was downloaded.

    The build leaves out any whose inputs or download groups are missing.
    """
    cimt = found.of(CIMT_SOURCE)
    tariff_database = found.of(USITC_TARIFF_DATABASE_SOURCE)
    return [
        *(
            transformer
            for flow in CIMT_FLOWS
            for transformer in (
                TradeMonthly(flow, [s.name for s in cimt if cimt_flow_of(s.item)[0] == flow]),
                CodesMonthly(flow),
            )
        ),
        CodeContinuity(CIMT_FLOWS),
        PartnerTradeMonthly(),
        ServicesTradeAnnual(),
        ProvincialTradeMonthly(),
        HtsListCodes(),
        CbpEnergyCodes(found.names(CBP_SOURCE)),
        FederalRegisterDocuments(_only_folders(found.items(FEDERAL_REGISTER_SOURCE))),
        GazetteInstruments(_only_folders(found.items(CANADA_GAZETTE_SOURCE))),
        GazetteScheduleItems(_only_folders(found.items(CANADA_GAZETTE_SOURCE))),
        TariffMeasures(),
        TariffMeasureDocuments(),
        TariffProductSpells(hts_release_names(_only_folders(found.items(USITC_HTS_SOURCE)))),
        TariffBaseRates([tariff_database_year(source.name) for source in tariff_database]),
        TariffDatabaseCitations(
            [(tariff_database_year(s.name), folders[-1]) for s, folders in tariff_database.items()]
        ),
    ]


MODELS: dict[str, Callable[[Downloads], list[Transformer]]] = {
    SITE: site_models,
    RESEARCH: research_models,
}


def _only_folders(items: Sequence[tuple]) -> list[Path]:
    """The download folders of a group with one source (or all its sources' folders, in order)."""
    return [folder for _, folders in items for folder in folders]


def hts_release_names(folders: Sequence[Path]) -> list[tuple[date, str]]:
    """Each tariff schedule release's start date and USITC name, from its manifest."""
    found = []
    for folder in folders:
        manifest = json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
        found.append((date.fromisoformat(manifest["release"]), manifest["hts_release"]))
    return found
