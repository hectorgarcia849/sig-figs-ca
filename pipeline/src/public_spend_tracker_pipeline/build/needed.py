"""Whether a new build is needed: are the downloads newer than the newest build?

"pst update" downloads, then builds only if this says there is something new.
Run every weekday, it would otherwise make an identical build every day.

The newest complete build's manifest records which release of each table it
used, and the newest batch of each news source. If any table's newest download
is a different release, a news source has a newer batch, or there is no
complete build yet, a build is needed. Nothing is remembered between runs, so
a build that failed (for example after Statistics Canada changed a table) is
simply tried again the next time.
"""

from __future__ import annotations

import json
from pathlib import Path

from public_spend_tracker_pipeline.common.paths import (
    BUILD_MANIFEST_FILE_NAME,
    serving_build_folder,
    stored_builds,
)
from public_spend_tracker_pipeline.common.settings import DATA_ROOT
from public_spend_tracker_pipeline.registry import BATCHES, SITE, groups_of


def reasons_to_build(data_root: Path = DATA_ROOT) -> list[str]:
    """Why a new build is needed, one line per reason; empty if none is."""
    manifests = [
        serving_build_folder(build_id, data_root) / BUILD_MANIFEST_FILE_NAME
        for build_id in stored_builds(data_root)
    ]
    complete = [manifest for manifest in manifests if manifest.is_file()]
    if not complete:
        return ["there is no complete build yet"]

    newest = json.loads(complete[-1].read_text(encoding="utf-8"))
    used = {source["table_name"]: source["release"] for source in newest["sources"]}

    reasons = []
    for group in groups_of(SITE):
        for source in group.sources:
            downloads = source.download_ids(data_root)
            if not downloads:
                continue  # never downloaded: the build will say so
            if used.get(source.name) != downloads[-1]:
                what = "news batch" if source.kind == BATCHES else "release"
                reasons.append(
                    f"{source.name}: {what} {downloads[-1]} is not in build "
                    f"{newest['build_id']} (it used {used.get(source.name, 'none')})"
                )
    return reasons
