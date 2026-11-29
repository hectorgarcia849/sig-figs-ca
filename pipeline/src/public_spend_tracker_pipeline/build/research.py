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

"pst lineage --research" draws the newest research build, as for the site's.
"""

from __future__ import annotations

import logging
from pathlib import Path

from public_spend_tracker_pipeline.build.run import BuildError, latest_releases, run_build
from public_spend_tracker_pipeline.common.logs import start_logging, stop_logging
from public_spend_tracker_pipeline.common.paths import (
    RESEARCH_DATABASE_FILE_NAME,
    complete_releases,
    new_build_id,
    raw_release_folder,
    raw_table_folder,
    research_root,
)
from public_spend_tracker_pipeline.common.settings import (
    CIMT_FLOWS,
    DATA_ROOT,
    PublishedFile,
    cimt_files,
    cimt_flow_of,
)
from public_spend_tracker_pipeline.transform.base import Transformer
from public_spend_tracker_pipeline.transform.model_cimt import (
    CodeContinuity,
    CodesMonthly,
    TradeMonthly,
)
from public_spend_tracker_pipeline.transform.staged_cimt import StagedCimtNames, StagedCimtTrade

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
    """The model transformers, reading the year files that were downloaded (all, if not given)."""
    files = list(releases) if releases is not None else list(cimt_files())
    model: list[Transformer] = []
    for flow in CIMT_FLOWS:
        year_files = [f.name for f in files if cimt_flow_of(f)[0] == flow]
        model += [TradeMonthly(flow, year_files), CodesMonthly(flow)]
    model.append(CodeContinuity(CIMT_FLOWS))
    return model


def build_research(data_root: Path = DATA_ROOT) -> int:
    """Build the research database from everything downloaded. Returns 0 if it worked, else 1."""
    build_id = new_build_id()
    log_path = start_logging("research-build", build_id, data_root)
    root = research_root(data_root)
    try:
        releases = find_cimt_releases(root)
        run_build(
            research_staged_transformers(releases),
            research_model_transformers(releases),
            latest_releases(releases),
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
