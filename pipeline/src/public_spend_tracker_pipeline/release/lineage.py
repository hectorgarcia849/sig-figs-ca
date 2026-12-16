"""The lineage page: one build traced from its downloads to the site, step by step.

Run it from the repository root with:

    uv run pst lineage                  the newest complete build
    uv run pst lineage <build_id>       a particular build
    uv run pst lineage --out page.html  save it somewhere else

It writes one HTML page (no internet needed to open it), by default in the
build's folder as lineage.html, and prints where. The page has:

    A graph       downloads -> staged -> model (in the order they are built)
                  -> serving database -> site export. Click a box to light up
                  everything it comes from and everything made from it.
    Details       for every box: what it is, its rows, files and fingerprints,
                  every check and its result, and the code that made it.
    Notes         anything a reviewer should know, e.g. datasets in the code
                  that this build does not have yet.

Nothing is worked out again: everything comes from what the build recorded.

    The graph and the checks come from the build manifest
        (serving/build=<id>/build_manifest.json).
    Each download's address, release, files and fingerprints come from its
        own manifest (raw/.../_manifest.json).
    The code shown is the code the build was made from: each transformer's
        class as it was at the build's git commit, and schema/serving.sql at
        that commit, compared with the fingerprint the build recorded. If the
        build was made with uncommitted changes, the page says so.

Some datasets declare no inputs: their rows come from values written in the
code (for example, the list of parties), or from downloads they read
themselves. Those downloads are linked with a dashed line (see READS_DOWNLOADS
below), and the page says so.
"""

from __future__ import annotations

import ast
import hashlib
import html
import inspect
import json
import re
import subprocess
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from public_spend_tracker_pipeline.build.research import every_research_model_transformer
from public_spend_tracker_pipeline.build.run import model_transformers
from public_spend_tracker_pipeline.common.paths import (
    BUILD_MANIFEST_FILE_NAME,
    MANIFEST_FILE_NAME,
    MODEL,
    STAGED,
    complete_batches,
    complete_releases,
    raw_batch_folder,
    raw_release_folder,
    raw_table_folder,
    research_root,
    serving_build_folder,
)
from public_spend_tracker_pipeline.common.settings import (
    CANADA_GAZETTE_ISSUES,
    DATA_ROOT,
    ELECTIONS_FILES,
    FEDERAL_REGISTER_DOCUMENTS,
    LAND_OUTLINE_FILE,
    NEWS_SOURCES,
    PUBLISHED_FILES,
    REPOSITORY_ROOT,
    RESEARCH_STATCAN_TABLES,
    STATCAN_TABLES,
    USITC_TARIFF_DATABASE_FIRST_YEAR,
    cimt_files,
    usitc_tariff_database_file,
)
from public_spend_tracker_pipeline.extract import statcan
from public_spend_tracker_pipeline.extract.news import NEWS_TABLE
from public_spend_tracker_pipeline.release.approve import (
    ApprovalError,
    approved_build,
    newest_complete_build,
)
from public_spend_tracker_pipeline.release.export import (
    EXPORT_FILES,
    MAP_FILE_NAME,
    META_FILE_NAME,
    NEWS_FILE,
    RIDING_FILES,
)
from public_spend_tracker_pipeline.transform.base import Transformer
from public_spend_tracker_pipeline.transform.model_trade_documents import (
    FederalRegisterDocuments,
    GazetteInstruments,
    GazetteScheduleItems,
)
from public_spend_tracker_pipeline.transform.staged_cimt import StagedCimtNames, StagedCimtTrade
from public_spend_tracker_pipeline.transform.staged_elections import staged_elections_transformer
from public_spend_tracker_pipeline.transform.staged_statcan import StagedStatCanTable
from public_spend_tracker_pipeline.transform.tariff_database import TariffDatabaseCitations

# The page's file name, in the build's folder.
LINEAGE_FILE_NAME = "lineage.html"

# The kinds of box on the graph, left to right.
RAW = "raw"
SERVING = "serving"
EXPORT = "export"

# Downloads read directly by a step that is not a staged dataset: the
# datasets (or the site export) that read them. Shown as dashed lines.
# Research downloads are named as the build manifest names them: the Federal
# Register and Canada Gazette by their table ("documents", "issues").
READS_DOWNLOADS: dict[str, tuple[str, ...]] = {
    **{source.name: ("news_items",) for source in NEWS_SOURCES},
    LAND_OUTLINE_FILE.name: (EXPORT,),
    FEDERAL_REGISTER_DOCUMENTS.table: (FederalRegisterDocuments.name,),
    CANADA_GAZETTE_ISSUES.table: (GazetteInstruments.name, GazetteScheduleItems.name),
    # Only each file's download manifest is read: when it was downloaded, and its fingerprint.
    **{
        usitc_tariff_database_file(year).name: (TariffDatabaseCitations.name,)
        for year in range(USITC_TARIFF_DATABASE_FIRST_YEAR, date.today().year + 1)
    },
}

# Box sizes and gaps on the graph, in pixels.
BOX_WIDTH = 210
BOX_HEIGHT = 46
COLUMN_GAP = 64
ROW_GAP = 12
MARGIN = 16
TITLE_HEIGHT = 30
# How many times boxes are reordered to untangle the lines.
ORDERING_PASSES = 4

# Reads one file as it was at a git commit: (commit, path) -> text, or None.
FileAtCommit = Callable[[str, str], str | None]


class LineageError(Exception):
    """The page could not be made, for example because the build is incomplete."""


@dataclass
class CodeBlock:
    """Code shown in a box's details: a title, the code, and where it came from."""

    title: str
    text: str
    note: str = ""


@dataclass
class Node:
    """One box on the graph and everything its details show.

    facts     (label, value) pairs; a value starting with "http" becomes a link
    tables    small tables: (title, column names, rows)
    checks    each check's name, whether it passed, and its detail
    """

    id: str
    kind: str
    name: str
    subtitle: str
    description: str = ""
    facts: list[tuple[str, str]] = field(default_factory=list)
    tables: list[tuple[str, list[str], list[list[str]]]] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    code: list[CodeBlock] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    column: int = 0


@dataclass
class Lineage:
    """A whole build's lineage: its boxes, the lines between them, and notes."""

    build_id: str
    approved: bool
    manifest: dict
    nodes: dict[str, Node]
    edges: list[tuple[str, str]]
    dashed: set[tuple[str, str]]
    notes: list[str]
    research: bool = False


# --- Reading the build ------------------------------------------------------


def read_lineage(
    build_id: str,
    data_root: Path = DATA_ROOT,
    repository_root: Path = REPOSITORY_ROOT,
    file_at_commit: FileAtCommit | None = None,
    research: bool = False,
) -> Lineage:
    """Everything the page shows about one build, from what the build recorded.

    data_root is the folder the build is in: data/ for the site's builds,
    data/research/ for research builds (research=True), which have no site export.
    """
    manifest_file = serving_build_folder(build_id, data_root) / BUILD_MANIFEST_FILE_NAME
    if not manifest_file.is_file():
        raise LineageError(f"Build {build_id} is not complete: {manifest_file} does not exist")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    code = CodeReader(
        manifest.get("code", {}),
        repository_root,
        file_at_commit or _git_file_reader(repository_root),
    )

    nodes: dict[str, Node] = {}
    edges: list[tuple[str, str]] = []
    dashed: set[tuple[str, str]] = set()
    datasets = manifest["datasets"]
    staged_by_name: dict[str, list[dict]] = defaultdict(list)
    for dataset in datasets:
        if dataset["stage"] == STAGED:
            staged_by_name[dataset["name"]].append(dataset)
    # The download each staged dataset reads: its own name, unless it says otherwise.
    staged_source = {
        name: releases[0].get("source") or name for name, releases in staged_by_name.items()
    }
    model = [dataset for dataset in datasets if dataset["stage"] == MODEL]

    for source in manifest["sources"]:
        node = _raw_node(source, staged_by_name.get(source["table_name"], []), data_root)
        nodes[node.id] = node

    for name, releases in staged_by_name.items():
        node = _staged_node(name, releases, code, data_root, staged_source[name])
        nodes[node.id] = node
        raw_id = _node_id(RAW, staged_source[name])
        if raw_id in nodes:
            edges.append((raw_id, node.id))
        else:
            node.warnings.append("The build lists no download for this dataset.")

    in_code = every_research_model_transformer() if research else model_transformers({}, {}, {})
    current_transformers = {t.name: t for t in in_code}
    for dataset in model:
        node = _model_node(dataset, current_transformers.get(dataset["name"]), code)
        nodes[node.id] = node
        for input_name in dataset["inputs"]:
            stage = STAGED if input_name in staged_by_name else MODEL
            edges.append((_node_id(stage, input_name), node.id))

    for source_name, readers in READS_DOWNLOADS.items():
        raw_id = _node_id(RAW, source_name)
        for reader in readers:
            reader_id = EXPORT if reader == EXPORT else _node_id(MODEL, reader)
            if raw_id in nodes and (reader == EXPORT or reader_id in nodes):
                edges.append((raw_id, reader_id))
                dashed.add((raw_id, reader_id))

    serving = _serving_node(manifest, code)
    nodes[serving.id] = serving
    edges.extend((_node_id(MODEL, dataset["name"]), serving.id) for dataset in model)
    if not research:
        export = _export_node()
        nodes[export.id] = export
        edges.append((serving.id, export.id))

    edges = [(a, b) for a, b in edges if a in nodes and b in nodes]
    _place_in_columns(nodes, edges)
    notes = _notes(manifest, model, current_transformers, code)
    return Lineage(
        build_id=build_id,
        approved=not research and approved_build(data_root) == build_id,
        research=research,
        manifest=manifest,
        nodes=nodes,
        edges=edges,
        dashed=dashed,
        notes=notes,
    )


def _node_id(kind: str, name: str) -> str:
    """A box's ID, also used in the page's addresses: e.g. "model--spending"."""
    return f"{kind}--{name}"


def _raw_node(source: dict, staged_releases: list[dict], data_root: Path) -> Node:
    """A download: where it comes from, and every release the build used."""
    name = source["table_name"]
    found = _find_source(name)
    releases = sorted({entry["release"] for entry in staged_releases}) or [source["release"]]
    node = Node(
        id=_node_id(RAW, name),
        kind=RAW,
        name=name,
        subtitle=source["source_id"],
        column=0,
    )
    node.facts.append(("Source ID", source["source_id"]))
    if found is not None:
        kind, item = found
        node.description = getattr(item, "purpose", "")
        title = getattr(item, "title_en", "")
        if title:
            node.facts.append(("Title", title))
        for label, attribute in (("Publisher", "publisher"), ("Licence", "licence")):
            if value := getattr(item, attribute, ""):
                node.facts.append((label, value))
    node.facts.append(("Newest release used", source["release"]))
    node.facts.append(("Fetched", source["fetched_at"]))

    rows = []
    for release in releases:
        download = _download_manifest(name, release, data_root)
        if download is None:
            rows.append([release, "(not on this computer)", "", "", ""])
            continue
        node.description = node.description or download.get("title_en", "")
        files = download.get("files") or []
        if not files and "pages" in download:
            pages = download["pages"]
            rows.append([release, f"{len(pages):,} pages", "", "", download.get("fetched_at", "")])
        for file in files:
            rows.append([
                release,
                file.get("name", ""),
                file.get("url", ""),
                _short_hash(file.get("sha256", "")),
                f"{file['size_bytes']:,} bytes" if "size_bytes" in file else "",
            ])  # fmt: skip
    node.tables.append(
        ("Files downloaded", ["Release", "File", "Address", "SHA-256", "Size"], rows)
    )
    return node


def _find_source(name: str) -> tuple[str, object] | None:
    """Which kind of source a download is, and its entry in settings."""
    for table in (*STATCAN_TABLES, *RESEARCH_STATCAN_TABLES):
        if table.name == name:
            return statcan.SOURCE_NAME, table
    for source_file in PUBLISHED_FILES:
        if source_file.name == name:
            return source_file.source, source_file
    for source in NEWS_SOURCES:
        if source.name == name:
            return NEWS_TABLE, source
    for source_file in cimt_files():
        if source_file.name == name:
            return source_file.source, source_file
    return None


def _download_manifest(name: str, release: str, data_root: Path) -> dict | None:
    """The download manifest of one release of a source, if it is on this computer."""
    folder = _release_folder(name, release, data_root)
    if folder is None or not (folder / MANIFEST_FILE_NAME).is_file():
        return None
    return json.loads((folder / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))


def _release_folder(name: str, release: str, data_root: Path) -> Path | None:
    """The folder of one release (or news batch) of a source."""
    found = _find_source(name)
    if found is None:
        return None
    kind, item = found
    if kind == NEWS_TABLE:
        return raw_batch_folder(item.name, NEWS_TABLE, release, data_root)
    table = item.product_id if kind == statcan.SOURCE_NAME else item.name
    try:
        return raw_release_folder(kind, table, date.fromisoformat(release), data_root)
    except ValueError:
        return None


def _latest_release_folder(name: str, data_root: Path) -> Path | None:
    """The newest complete download of a source on this computer, if any."""
    found = _find_source(name)
    if found is None:
        return None
    kind, item = found
    if kind == NEWS_TABLE:
        batches = complete_batches(raw_table_folder(item.name, NEWS_TABLE, data_root))
        return raw_batch_folder(item.name, NEWS_TABLE, batches[-1], data_root) if batches else None
    table = item.product_id if kind == statcan.SOURCE_NAME else item.name
    releases = complete_releases(raw_table_folder(kind, table, data_root))
    return raw_release_folder(kind, table, releases[-1], data_root) if releases else None


def _staged_node(
    name: str, releases: list[dict], code: CodeReader, data_root: Path, source: str
) -> Node:
    """A staged dataset: one table per release, each checked."""
    releases = sorted(releases, key=lambda entry: entry["release"] or "")
    newest = releases[-1]
    count = f"{len(releases)} release{'s' if len(releases) > 1 else ''}"
    node = Node(
        id=_node_id(STAGED, name),
        kind=STAGED,
        name=name,
        subtitle=f"{count}, {newest['rows']:,} rows",
        description=newest["description"],
        column=1,
    )
    node.tables.append((
        "Releases",
        ["Release", "Rows", "File", "SHA-256"],
        [[entry["release"] or "", f"{entry['rows']:,}", entry["file"], _short_hash(entry["sha256"])]
         for entry in releases],
    ))  # fmt: skip
    for entry in releases:
        node.checks.extend({**check, "release": entry["release"]} for check in entry["checks"])
    if source != name:
        node.facts.append(("Read from the download", source))
    transformer_class = _staged_class(name, data_root, source)
    if transformer_class is not None:
        node.code.append(code.class_block(transformer_class))
    return node


def _staged_class(name: str, data_root: Path, source: str) -> type[Transformer] | None:
    """The class that stages a source, found the way the build finds it."""
    if any(source_file.name == source for source_file in cimt_files()):
        return StagedCimtTrade if source == name else StagedCimtNames
    if any(table.name == name for table in (*STATCAN_TABLES, *RESEARCH_STATCAN_TABLES)):
        return StagedStatCanTable
    for source_file in ELECTIONS_FILES:
        if source_file.name == name:
            folder = _latest_release_folder(name, data_root)
            if folder is None:
                return None
            try:
                return type(staged_elections_transformer(source_file, folder))
            except (OSError, ValueError, KeyError):
                return None
    return None


def _model_node(dataset: dict, transformer: Transformer | None, code: CodeReader) -> Node:
    """A model dataset: its inputs, layout, checks and code."""
    name = dataset["name"]
    node = Node(
        id=_node_id(MODEL, name),
        kind=MODEL,
        name=name,
        subtitle=f"{dataset['rows']:,} rows",
        description=dataset["description"],
    )
    inputs = ", ".join(dataset["inputs"]) or "none declared"
    node.facts += [("Inputs", inputs), ("File", dataset["file"])]
    node.facts.append(("SHA-256", _short_hash(dataset["sha256"])))
    node.checks = list(dataset["checks"])
    if not dataset["inputs"]:
        reads = [source for source, readers in READS_DOWNLOADS.items() if name in readers]
        if reads:
            named = ", ".join(reads) if len(reads) <= 3 else f"{reads[0]} to {reads[-1]}"
            node.warnings.append(
                f"Declares no inputs: it reads the {named} downloads itself (dashed lines)."
            )
        else:
            node.warnings.append(
                "Declares no inputs: its rows come from values written in the code (see below)."
            )
    if transformer is None:
        node.warnings.append("This dataset is not in the current code.")
        return node
    if transformer.layout is not None:
        layout = transformer.layout
        node.tables.append((
            "Layout (how builds are compared), from the current code",
            ["Group", "Columns"],
            [["keys", ", ".join(layout.keys)],
             ["values", ", ".join(f"{column} ({how})" for column, how in layout.values.items())],
             ["tracked", ", ".join(layout.tracked)],
             ["ignored", ", ".join(layout.ignored)]],
        ))  # fmt: skip
    node.code.append(code.class_block(type(transformer)))
    return node


def _serving_node(manifest: dict, code: CodeReader) -> Node:
    """The database file the site and API read, with its measure views."""
    database = manifest.get("database", {})
    serving = manifest.get("serving") or {}
    file = database.get("file", "")
    research = not serving
    node = Node(
        id=SERVING,
        kind=SERVING,
        name=Path(file).name or "database",
        subtitle="model tables" if research else "model tables + measure views",
        description=(
            "The research database: open it read-only from your analysis."
            if research
            else "The database the site's export (and later the API) reads."
        ),
    )
    node.facts += [
        ("File", database.get("file", "")),
        ("SHA-256", _short_hash(database.get("sha256", ""))),
    ]
    node.checks = list(serving.get("checks", []))
    if sql_file := serving.get("sql_file"):
        block = code.file_block(sql_file, serving.get("sha256", ""))
        node.facts.append(("Views", ", ".join(_view_names(block.text)) or "none found"))
        node.code.append(block)
    return node


def _export_node() -> Node:
    """The site's JSON files: which tables and views each one reads."""
    node = Node(
        id=EXPORT,
        kind=EXPORT,
        name="site export",
        subtitle="web/data/*.json",
        description=(
            '"pst export" copies the approved build into these files; the site is built from them. '
            "The queries shown are the current code's."
        ),
    )
    files = [*EXPORT_FILES, *RIDING_FILES, NEWS_FILE]
    rows = [[file.file_name, ", ".join(_tables_read(file.query))] for file in files]
    rows.append([META_FILE_NAME, "build_info, sources"])
    rows.append([MAP_FILE_NAME, f"ridings, the {LAND_OUTLINE_FILE.name} download"])
    node.tables.append(("Files", ["File", "Reads"], rows))
    node.code += [CodeBlock(file.file_name, _dedent(file.query)) for file in files]
    return node


def _tables_read(query: str) -> list[str]:
    """The tables and views a query reads, from its FROM and JOIN clauses."""
    found = re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)", query, re.IGNORECASE)
    return list(dict.fromkeys(found))


def _view_names(sql: str) -> list[str]:
    """The views a SQL file creates."""
    pattern = r"CREATE\s+(?:OR\s+REPLACE\s+)?VIEW\s+([A-Za-z_][A-Za-z0-9_]*)"
    return re.findall(pattern, sql, re.IGNORECASE)


def _notes(
    manifest: dict,
    model: list[dict],
    current: dict[str, Transformer],
    code: CodeReader,
) -> list[str]:
    """What a reviewer should know about the build as a whole."""
    notes = []
    if code.uncommitted:
        notes.append(
            "This build was made with uncommitted changes, so its code may differ slightly "
            "from the commit shown."
        )
    if code.commit is None:
        notes.append("The build did not record its git commit, so the current code is shown.")
    built = {dataset["name"] for dataset in model}
    if missing := sorted(set(current) - built):
        notes.append(
            "In the current code but not in this build: "
            f"{', '.join(missing)}. The next build will include "
            + ("it." if len(missing) == 1 else "them.")
        )
    if gone := sorted(built - set(current)):
        notes.append(f"In this build but no longer in the code: {', '.join(gone)}.")
    failed = [
        check["name"]
        for dataset in manifest["datasets"]
        for check in dataset["checks"]
        if not check["passed"]
    ]
    if failed:
        notes.append(f"Failed checks: {', '.join(failed)}.")
    return notes


# --- Reading the code a build was made from ---------------------------------


class CodeReader:
    """Shows code as it was at the build's commit, falling back to the current code."""

    def __init__(self, code: dict, repository_root: Path, file_at_commit: FileAtCommit) -> None:
        self.commit: str | None = code.get("git_commit")
        self.uncommitted = bool(code.get("uncommitted_changes"))
        self.repository_root = repository_root
        self.file_at_commit = file_at_commit

    def _at_commit(self, relative_path: str) -> str | None:
        if self.commit is None:
            return None
        return self.file_at_commit(self.commit, relative_path)

    def _commit_note(self) -> str:
        note = f"As at commit {self.commit[:7]}, which this build was made from."
        if self.uncommitted:
            note += " The build had uncommitted changes, so it may have differed slightly."
        return note

    def class_block(self, cls: type) -> CodeBlock:
        """A transformer's class: at the build's commit if found there, else the current code."""
        title = f"{cls.__name__} ({cls.__module__.rsplit('.', 1)[-1]}.py)"
        source_file = Path(inspect.getsourcefile(cls) or "").resolve()
        try:
            relative = source_file.relative_to(self.repository_root.resolve()).as_posix()
        except ValueError:
            relative = None
        if relative is not None and (text := self._at_commit(relative)) is not None:
            if (segment := _class_segment(text, cls.__name__)) is not None:
                return CodeBlock(title, segment, self._commit_note())
        return CodeBlock(
            title,
            inspect.getsource(cls),
            "The current code: this class was not found at the build's commit.",
        )

    def file_block(self, relative_path: str, recorded_sha256: str) -> CodeBlock:
        """A whole file, at the build's commit, checked against the fingerprint recorded."""
        text = self._at_commit(relative_path)
        if text is not None:
            matches = _sha256_text(text) == recorded_sha256
            check = (
                "Its fingerprint matches the one the build recorded."
                if matches
                else "Its fingerprint does NOT match the one the build recorded."
            )
            return CodeBlock(relative_path, text, f"{self._commit_note()} {check}")
        path = self.repository_root / relative_path
        if not path.is_file():
            return CodeBlock(relative_path, "", "Not found.")
        text = path.read_text(encoding="utf-8")
        matches = _sha256_text(text) == recorded_sha256
        return CodeBlock(
            relative_path,
            text,
            "The current file. "
            + ("It matches" if matches else "It does NOT match")
            + " the fingerprint the build recorded.",
        )


def _class_segment(module_text: str, class_name: str) -> str | None:
    """The source of one top-level class in a module's text, if it is there."""
    try:
        tree = ast.parse(module_text)
    except SyntaxError:
        return None
    for item in tree.body:
        if isinstance(item, ast.ClassDef) and item.name == class_name:
            start = min([item.lineno, *(d.lineno for d in item.decorator_list)])
            lines = module_text.splitlines()[start - 1 : item.end_lineno]
            return "\n".join(lines) + "\n"
    return None


def _git_file_reader(repository_root: Path) -> FileAtCommit:
    """Reads files from git history: "git show <commit>:<path>"."""

    def read(commit: str, relative_path: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", "show", f"{commit}:{relative_path}"],
                cwd=repository_root,
                capture_output=True,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError):
            return None
        return result.stdout.decode("utf-8")

    return read


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _short_hash(sha256: str) -> str:
    return sha256[:12]


def _dedent(text: str) -> str:
    lines = [line for line in text.strip("\n").splitlines()]
    indents = [len(line) - len(line.lstrip()) for line in lines[1:] if line.strip()]
    cut = min(indents, default=0)
    return "\n".join([lines[0].strip(), *(line[cut:] for line in lines[1:])]) + "\n"


# --- Laying out the graph ---------------------------------------------------


def _place_in_columns(nodes: dict[str, Node], edges: list[tuple[str, str]]) -> None:
    """Put each box in a column: downloads, staged, model in build order, serving, export.

    A model dataset's column is one past the furthest-right model dataset it
    reads, so every line runs left to right.
    """
    model_inputs: dict[str, list[str]] = defaultdict(list)
    for source, target in edges:
        if nodes[target].kind == MODEL and nodes[source].kind == MODEL:
            model_inputs[target].append(source)

    depth: dict[str, int] = {}

    def depth_of(node_id: str) -> int:
        if node_id not in depth:
            depth[node_id] = 0  # guards against loops; the build refuses those anyway
            depth[node_id] = max((depth_of(i) + 1 for i in model_inputs[node_id]), default=0)
        return depth[node_id]

    model_ids = [node_id for node_id, node in nodes.items() if node.kind == MODEL]
    deepest = max((depth_of(node_id) for node_id in model_ids), default=0)
    for node in nodes.values():
        if node.kind == RAW:
            node.column = 0
        elif node.kind == STAGED:
            node.column = 1
        elif node.kind == MODEL:
            node.column = 2 + depth_of(node.id)
        elif node.kind == SERVING:
            node.column = 3 + deepest
        else:
            node.column = 4 + deepest


def column_order(nodes: dict[str, Node], edges: list[tuple[str, str]]) -> list[list[str]]:
    """The boxes of each column, top to bottom, ordered to keep lines short.

    Each box moves towards the average position of the boxes it is joined to
    (the "barycentre" method), a few times over, alternating direction.
    """
    columns: dict[int, list[str]] = defaultdict(list)
    for node_id, node in nodes.items():
        columns[node.column].append(node_id)
    order = [columns[index] for index in range(max(columns) + 1)] if columns else []
    before: dict[str, list[str]] = defaultdict(list)
    after: dict[str, list[str]] = defaultdict(list)
    for source, target in edges:
        after[source].append(target)
        before[target].append(source)

    def position() -> dict[str, float]:
        return {node_id: row for column in order for row, node_id in enumerate(column)}

    for sweep in range(ORDERING_PASSES):
        forward = sweep % 2 == 0
        indexes = range(1, len(order)) if forward else range(len(order) - 2, -1, -1)
        for index in indexes:
            rows = position()
            neighbours = before if forward else after

            def weight(node_id: str, rows=rows, neighbours=neighbours) -> float:
                joined = [rows[n] for n in neighbours[node_id] if n in rows]
                return sum(joined) / len(joined) if joined else rows[node_id]

            order[index] = sorted(order[index], key=weight)
    return order


# --- Writing the page -------------------------------------------------------


COLUMN_TITLES = {RAW: "Downloads", STAGED: "Staged", MODEL: "Model", SERVING: "Serving"}
EXPORT_TITLE = "Site"

STYLE = """
:root { --bg:#fbfbf9; --panel:#fff; --ink:#1f1e1c; --muted:#6b6a65; --line:#d8d6cf;
  --raw:#f1efe8; --raw-b:#888780; --staged:#e6f1fb; --staged-b:#378add; --model:#e1f5ee;
  --model-b:#1d9e75; --serving:#eeedfe; --serving-b:#7f77dd; --export:#faeeda; --export-b:#ba7517;
  --pass:#3b6d11; --fail:#a32d2d; --warn:#854f0b; --hi:#d85a30; }
@media (prefers-color-scheme: dark) { :root { --bg:#1c1c1a; --panel:#262624; --ink:#ecebe6;
  --muted:#a3a29b; --line:#45443f; --raw:#2c2c2a; --raw-b:#888780; --staged:#0c2c4a;
  --staged-b:#85b7eb; --model:#08352b; --model-b:#5dcaa5; --serving:#26215c; --serving-b:#afa9ec;
  --export:#412402; --export-b:#ef9f27; --pass:#97c459; --fail:#f09595; --warn:#fac775;
  --hi:#f0997b; } }
* { box-sizing: border-box; }
body { margin:0; font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif; background:var(--bg);
  color:var(--ink); }
header, main { max-width: 1200px; margin: 0 auto; padding: 16px 20px; }
.wide { padding: 0 20px; }
h1 { font-size:22px; font-weight:600; margin:0 0 4px; } h2 { font-size:18px; margin:24px 0 8px; }
h3 { font-size:15px; margin:18px 0 6px; }
.meta { color:var(--muted); font-size:14px; } .chip { display:inline-block; padding:1px 8px;
  border-radius:10px; font-size:13px; border:1px solid var(--line); margin-right:6px; }
.chip.ok { color:var(--pass); border-color:var(--pass); } .chip.cand { color:var(--warn);
  border-color:var(--warn); }
.notes li { color:var(--warn); } .warn { color:var(--warn); }
.graph { overflow-x:auto; border:1px solid var(--line); border-radius:10px;
  background:var(--panel); }
svg text { font: 12px system-ui,sans-serif; fill: var(--ink); } svg .sub { fill: var(--muted);
  font-size: 11px; } svg .coltitle { font-size: 12px; fill: var(--muted); font-weight: 600; }
.box rect { stroke-width:1; } .box { cursor:pointer; } .box:focus { outline:none; }
.box:focus rect, .box.sel rect { stroke: var(--hi); stroke-width: 2.5; }
.k-raw rect { fill:var(--raw); stroke:var(--raw-b); } .k-staged rect { fill:var(--staged);
  stroke:var(--staged-b); } .k-model rect { fill:var(--model); stroke:var(--model-b); }
.k-serving rect { fill:var(--serving); stroke:var(--serving-b); } .k-export rect {
  fill:var(--export); stroke:var(--export-b); }
.edge { fill:none; stroke:var(--line); stroke-width:1.2; } .edge.dash { stroke-dasharray:5 4; }
.edge.on { stroke:var(--hi); stroke-width:2; } .dim { opacity:.25; }
.detail { background:var(--panel); border:1px solid var(--line); border-radius:10px;
  padding:4px 18px 14px; margin-top:16px; }
table { border-collapse:collapse; width:100%; font-size:13px; margin:4px 0 8px; }
th, td { text-align:left; padding:4px 8px; border-bottom:1px solid var(--line); vertical-align:top;
  overflow-wrap:anywhere; }
th { color:var(--muted); font-weight:600; } .pass { color:var(--pass); } .fail { color:var(--fail);
  font-weight:600; }
pre { background:var(--bg); border:1px solid var(--line); border-radius:8px; padding:10px;
  overflow-x:auto; font:12px/1.45 ui-monospace,Menlo,monospace; max-height:520px; }
.codenote { color:var(--muted); font-size:13px; margin:0 0 4px; }
dl { display:grid; grid-template-columns: 180px 1fr; gap:2px 12px; margin:8px 0; font-size:14px; }
dt { color:var(--muted); } dd { margin:0; overflow-wrap:anywhere; }
.list tr { cursor:pointer; } .list tr:hover td { background:var(--bg); }
a { color: var(--staged-b); }
"""

SCRIPT = """
const edges = JSON.parse(document.getElementById('lineage-edges').textContent);
const up = {}, down = {};
for (const [a, b] of edges) { (down[a] ||= []).push(b); (up[b] ||= []).push(a); }
function reach(start, next) {
  const seen = new Set([start]), todo = [start];
  while (todo.length) { for (const n of next[todo.pop()] || []) if (!seen.has(n)) {
    seen.add(n); todo.push(n); } }
  return seen;
}
function select(id) {
  const lit = new Set([...reach(id, up), ...reach(id, down)]);
  document.querySelectorAll('.box').forEach(b => {
    b.classList.toggle('dim', !lit.has(b.dataset.id));
    b.classList.toggle('sel', b.dataset.id === id);
  });
  document.querySelectorAll('.edge').forEach(e => {
    const on = lit.has(e.dataset.a) && lit.has(e.dataset.b);
    e.classList.toggle('on', on); e.classList.toggle('dim', !on);
  });
  document.querySelectorAll('.detail').forEach(d => { d.hidden = d.dataset.id !== id; });
  if (location.hash !== '#' + id) history.replaceState(null, '', '#' + id);
}
document.querySelectorAll('.box, .list tr[data-id]').forEach(el => {
  el.addEventListener('click', () => { select(el.dataset.id);
    if (el.tagName === 'TR') {
      document.getElementById('graph').scrollIntoView({behavior: 'smooth'}); } });
  el.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') {
    ev.preventDefault(); select(el.dataset.id); } });
});
const first = decodeURIComponent(location.hash.slice(1));
if (first && document.querySelector(`.box[data-id="${CSS.escape(first)}"]`)) select(first);
"""


def render_page(lineage: Lineage) -> str:
    """The whole page, as HTML text."""
    manifest = lineage.manifest
    code = manifest.get("code", {})
    commit = (code.get("git_commit") or "unknown")[:7]
    if lineage.research:
        status = '<span class="chip">Research build: never part of the site</span>'
    elif lineage.approved:
        status = '<span class="chip ok">Approved: the site shows this build</span>'
    else:
        status = '<span class="chip cand">Candidate: not approved</span>'

    total_checks = sum(len(node.checks) for node in lineage.nodes.values())
    failed = sum(not check["passed"] for node in lineage.nodes.values() for check in node.checks)
    check_chip = (
        f'<span class="chip ok">{total_checks} checks passed</span>'
        if not failed
        else f'<span class="chip cand">{failed} of {total_checks} checks failed</span>'
    )
    notes = "".join(f"<li>{_e(note)}</li>" for note in lineage.notes)
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>Lineage of build {_e(lineage.build_id)}</title>",
        f"<style>{STYLE}</style></head><body>",
        f"<header><h1>Data lineage: build {_e(lineage.build_id)}</h1>",
        f"<p class='meta'>{status}{check_chip}Made {_e(manifest.get('finished_at', ''))} "
        f"from commit {_e(commit)} · DuckDB {_e(manifest.get('versions', {}).get('duckdb', ''))}"
        "</p>",
        f"<ul class='notes'>{notes}</ul>" if notes else "",
        "<p class='meta'>Click a box to light up what it comes from and what is made from it, "
        "and to see its details below. Dashed lines: a download read directly, not through a "
        "staged dataset.</p></header>",
        f"<div class='wide'><div class='graph' id='graph'>{_graph_svg(lineage)}</div></div><main>",
        "<section class='detail' data-id=''><h2>Choose a box</h2><p class='meta'>Or pick a "
        "dataset from the list below.</p></section>",
        *(_detail_html(node) for node in lineage.nodes.values()),
        "<h2>Every box</h2>",
        _overview_table(lineage),
        "</main>",
        f"<script type='application/json' id='lineage-edges'>{_json_for_html(lineage.edges)}"
        "</script>",
        f"<script>{SCRIPT}</script></body></html>",
    ]
    return "\n".join(part for part in parts if part)


def _graph_svg(lineage: Lineage) -> str:
    """The graph: columns of boxes and curved lines between them."""
    order = column_order(lineage.nodes, lineage.edges)
    tallest = max((len(column) for column in order), default=1)
    height = MARGIN * 2 + TITLE_HEIGHT + tallest * (BOX_HEIGHT + ROW_GAP)
    width = MARGIN * 2 + len(order) * BOX_WIDTH + (len(order) - 1) * COLUMN_GAP
    where: dict[str, tuple[float, float]] = {}
    for index, column in enumerate(order):
        x = MARGIN + index * (BOX_WIDTH + COLUMN_GAP)
        top = MARGIN + TITLE_HEIGHT + (tallest - len(column)) * (BOX_HEIGHT + ROW_GAP) / 2
        for row, node_id in enumerate(column):
            where[node_id] = (x, top + row * (BOX_HEIGHT + ROW_GAP))

    parts = [
        f"<svg width='{width}' height='{height}' viewBox='0 0 {width} {height}' role='img' "
        f"aria-label='Lineage graph of build {_e(lineage.build_id)}'>"
    ]
    titled: set[str] = set()
    for index, column in enumerate(order):
        if not column:
            continue
        kind = lineage.nodes[column[0]].kind
        title = EXPORT_TITLE if kind == EXPORT else COLUMN_TITLES.get(kind, "")
        if kind == MODEL and MODEL in titled:
            title = ""
        titled.add(kind)
        x = MARGIN + index * (BOX_WIDTH + COLUMN_GAP)
        parts.append(f"<text class='coltitle' x='{x + 4}' y='{MARGIN + 14}'>{_e(title)}</text>")
    for source, target in lineage.edges:
        (x1, y1), (x2, y2) = where[source], where[target]
        x1, y1, y2 = x1 + BOX_WIDTH, y1 + BOX_HEIGHT / 2, y2 + BOX_HEIGHT / 2
        bend = max(COLUMN_GAP * 0.6, (x2 - x1) * 0.35)
        dash = " dash" if (source, target) in lineage.dashed else ""
        parts.append(
            f"<path class='edge{dash}' data-a='{_e(source)}' data-b='{_e(target)}' "
            f"d='M{x1:.0f} {y1:.0f} C{x1 + bend:.0f} {y1:.0f} {x2 - bend:.0f} {y2:.0f} "
            f"{x2:.0f} {y2:.0f}'/>"
        )
    for node_id, (x, y) in where.items():
        node = lineage.nodes[node_id]
        mark = " ⚠" if node.warnings else ""
        failed = any(not check["passed"] for check in node.checks)
        mark += " ✗" if failed else ""
        parts.append(
            f"<g class='box k-{node.kind}' data-id='{_e(node_id)}' tabindex='0' role='button' "
            f"aria-label='{_e(node.name)}'><rect x='{x:.0f}' y='{y:.0f}' width='{BOX_WIDTH}' "
            f"height='{BOX_HEIGHT}' rx='6'/>"
            f"<text x='{x + 10:.0f}' y='{y + 19:.0f}'>{_e(_fit(node.name + mark, 30))}</text>"
            f"<text class='sub' x='{x + 10:.0f}' y='{y + 35:.0f}'>"
            f"{_e(_fit(node.subtitle, 34))}</text>"
            "</g>"
        )
    parts.append("</svg>")
    return "".join(parts)


def _detail_html(node: Node) -> str:
    """One box's details, shown when it is clicked."""
    kind_names = {RAW: "Download", STAGED: "Staged dataset", MODEL: "Model dataset",
                  SERVING: "Serving database", EXPORT: "Site export"}  # fmt: skip
    parts = [
        f"<section class='detail' data-id='{_e(node.id)}' hidden>",
        f"<h2>{_e(node.name)} <span class='chip'>{_e(kind_names[node.kind])}</span></h2>",
    ]
    if node.description:
        parts.append(f"<p>{_e(node.description)}</p>")
    parts += [f"<p class='warn'>⚠ {_e(warning)}</p>" for warning in node.warnings]
    if node.facts:
        parts.append(
            "<dl>"
            + "".join(
                f"<dt>{_e(label)}</dt><dd>{_value(value)}</dd>" for label, value in node.facts
            )
            + "</dl>"
        )
    for title, columns, rows in node.tables:
        parts.append(f"<h3>{_e(title)}</h3>{_table(columns, rows)}")
    if node.checks:
        passed = sum(check["passed"] for check in node.checks)
        rows = [
            [
                check.get("release") or "",
                check["name"],
                "passed" if check["passed"] else "FAILED",
                check["detail"],
            ]
            for check in node.checks
        ]
        has_release = any(row[0] for row in rows)
        columns = ["Release", "Check", "Result", "Detail"] if has_release else [
            "Check", "Result", "Detail"]  # fmt: skip
        rows = rows if has_release else [row[1:] for row in rows]
        parts.append(f"<h3>Checks: {passed} of {len(node.checks)} passed</h3>")
        parts.append(_table(columns, rows, result_column=columns.index("Result")))
    for block in node.code:
        parts.append(f"<h3>Code: {_e(block.title)}</h3>")
        if block.note:
            parts.append(f"<p class='codenote'>{_e(block.note)}</p>")
        parts.append(f"<pre><code>{_e(block.text)}</code></pre>")
    parts.append("</section>")
    return "".join(parts)


def _overview_table(lineage: Lineage) -> str:
    """Every box in one list: kind, name, size and checks. Click a row to select it."""
    rows = []
    kinds = [RAW, STAGED, MODEL, SERVING, EXPORT]
    for node in sorted(
        lineage.nodes.values(), key=lambda n: (kinds.index(n.kind), n.column, n.name)
    ):
        passed = sum(check["passed"] for check in node.checks)
        checks = f"{passed} of {len(node.checks)}" if node.checks else ""
        rows.append(
            f"<tr data-id='{_e(node.id)}' tabindex='0'><td>{_e(node.kind)}</td>"
            f"<td>{_e(node.name)}{' ⚠' if node.warnings else ''}</td><td>{_e(node.subtitle)}</td>"
            f"<td>{_e(checks)}</td></tr>"
        )
    return (
        "<table class='list'><tr><th>Kind</th><th>Name</th><th>Size or source</th>"
        f"<th>Checks passed</th></tr>{''.join(rows)}</table>"
    )


def _table(columns: list[str], rows: Iterable[list[str]], result_column: int | None = None) -> str:
    head = "".join(f"<th>{_e(column)}</th>" for column in columns)
    body = []
    for row in rows:
        cells = []
        for index, cell in enumerate(row):
            css = ""
            if index == result_column:
                css = " class='pass'" if cell == "passed" else " class='fail'"
            cells.append(f"<td{css}>{_value(cell)}</td>")
        body.append(f"<tr>{''.join(cells)}</tr>")
    return f"<table><tr>{head}</tr>{''.join(body)}</table>"


def _value(value: str) -> str:
    """A value for the page: a link if it is a web address, otherwise plain text."""
    if value.startswith(("http://", "https://")):
        return f"<a href='{_e(value)}'>{_e(value)}</a>"
    return _e(value)


def _fit(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _json_for_html(value: object) -> str:
    """JSON that is safe inside a <script> element."""
    return json.dumps(value).replace("</", "<\\/")


# --- Command ----------------------------------------------------------------


def write_lineage(
    data_root: Path = DATA_ROOT,
    build_id: str | None = None,
    out: Path | None = None,
    research: bool = False,
) -> int:
    """Make the lineage page of a build (the newest complete one by default).

    research=True traces a research build (data/research) instead of a site
    build. Saves the page in the build's folder as lineage.html, or at out.
    Returns 0 if it worked, 1 if not.
    """
    if research:
        data_root = research_root(data_root)
    try:
        build_id = build_id or newest_complete_build(data_root)
        lineage = read_lineage(build_id, data_root, research=research)
    except (LineageError, ApprovalError) as error:
        print(f"No lineage page made: {error}")
        return 1
    path = out or serving_build_folder(build_id, data_root) / LINEAGE_FILE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_page(lineage), encoding="utf-8")
    for note in lineage.notes:
        print(f"Note: {note}")
    print(f"Lineage of build {build_id}: {path}")
    print("Open it in a browser.")
    return 0
