"""Storing many small documents in batches: shared by the Federal Register and Gazette extractors.

Like news (extract/news.py), these sources have no releases: each run
downloads the documents we do not hold yet. A run saves them in batches, each
a folder that holds

    the lists the run fetched (e.g. a month's Federal Register search results)
    documents.zip   the documents themselves, exactly as downloaded
    _manifest.json  what was asked for, from where, when, each document's
                    fingerprint, and anything that could not be saved

for example

    data/research/raw/source=federal_register/table=documents/batch=20261129-031500-001/

A batch is written to a temporary folder and only becomes a batch once its
manifest is in (extract/files.py), so an interrupted run loses at most one
batch: the next run asks for those documents again.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    complete_batches,
    raw_batch_folder,
    raw_table_folder,
)
from public_spend_tracker_pipeline.extract.files import new_release_folder

# The zip file inside each batch folder that holds the batch's documents.
DOCUMENTS_FILE_NAME = "documents.zip"

# What happened to one document or page.
SAVED = "saved"
FAILED = "failed"


@dataclass(frozen=True)
class Saved:
    """One file to put in a batch.

    name     Its name inside documents.zip (or, for a list, inside the batch folder).
    content  The bytes, exactly as downloaded.
    """

    name: str
    content: bytes

    @property
    def sha256(self) -> str:
        """A fingerprint of the content."""
        return hashlib.sha256(self.content).hexdigest()


def now_utc() -> str:
    """The current UTC time as manifests record it, e.g. "2026-11-29T03:15:00+00:00"."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def stored_manifests(source: str, table: str, data_root: Path) -> Iterator[tuple[str, Path, dict]]:
    """Every complete batch of a table, oldest first: (batch ID, folder, manifest)."""
    for batch_id in complete_batches(raw_table_folder(source, table, data_root)):
        folder = raw_batch_folder(source, table, batch_id, data_root)
        manifest = json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
        yield batch_id, folder, manifest


def save_batch(
    source: str,
    table: str,
    batch_id: str,
    data_root: Path,
    lists: list[Saved],
    documents: list[Saved],
    manifest: dict,
) -> Path:
    """Save one batch: its lists as files, its documents in documents.zip, then its manifest.

    manifest is written as given, plus the batch ID and the name of the zip
    (None when the batch has no documents, e.g. only a refreshed list).
    """
    folder = raw_batch_folder(source, table, batch_id, data_root)
    with new_release_folder(folder) as temp:
        for listed in lists:
            (temp / listed.name).write_bytes(listed.content)
        if documents:
            with zipfile.ZipFile(temp / DOCUMENTS_FILE_NAME, "w", zipfile.ZIP_DEFLATED) as zipped:
                for document in documents:
                    zipped.writestr(document.name, document.content)
        full = {
            "batch": batch_id,
            **manifest,
            "documents_file": DOCUMENTS_FILE_NAME if documents else None,
        }
        text = json.dumps(full, indent=2, ensure_ascii=False)
        (temp / MANIFEST_FILE_NAME).write_text(text + "\n", encoding="utf-8")
    return folder


def batch_ids(run_id: str) -> Iterator[str]:
    """Batch IDs for one run, in order: "20261129-031500-001", "20261129-031500-002", ..."""
    number = 0
    while True:
        number += 1
        yield f"{run_id}-{number:03d}"
