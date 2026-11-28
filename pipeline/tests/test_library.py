"""Tests for the private news library, and for keeping it private.

Most tests make the library without its search index, which needs DuckDB's
full-text search extension (downloaded from DuckDB's site the first time).
The search tests are skipped when the extension cannot be loaded.
"""

import ast
from pathlib import Path

import duckdb
import pytest
from test_extract_news import entry, link, news_releases
from test_model_news import FakeCanadaWithFullPages, download

import public_spend_tracker_pipeline
from public_spend_tracker_pipeline.common.paths import library_file
from public_spend_tracker_pipeline.library import make_library, run_search, search


@pytest.fixture
def downloaded(tmp_path):
    fake = FakeCanadaWithFullPages(news_releases(entry(1, 20), entry(2, 21)))
    fake.gone.add(link(1))
    download(fake, tmp_path)
    return tmp_path


def search_extension_loads() -> bool:
    try:
        duckdb.sql("INSTALL fts")
        duckdb.sql("LOAD fts")
    except duckdb.Error:
        return False
    return True


needs_search = pytest.mark.skipif(
    not search_extension_loads(), reason="DuckDB's full-text search extension is not available"
)


def test_the_library_holds_each_saved_page_text(downloaded):
    path = make_library(downloaded, with_index=False)

    assert path == library_file(downloaded)
    with duckdb.connect(str(path), read_only=True) as db:
        rows = db.sql("SELECT link, title, departments, text FROM news_text").fetchall()
    [(saved_link, title, departments, text)] = rows  # the gone page has no text
    assert (saved_link, title) == (link(2), "Article 2")
    assert departments == ["Department of Finance Canada", "Bank of Canada"]
    assert text.startswith("Canada takes next steps\nFrom: Department of Finance Canada")
    assert "jane.press" not in text  # the contacts are left out


def test_making_it_again_replaces_it_and_leaves_no_work_file(downloaded):
    make_library(downloaded, with_index=False)
    make_library(downloaded, with_index=False)
    assert [path.name for path in library_file(downloaded).parent.iterdir()] == ["library.duckdb"]


def test_a_library_with_no_news_is_empty(tmp_path):
    path = make_library(tmp_path, with_index=False)
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.sql("SELECT count(*) FROM news_text").fetchall() == [(0,)]


@needs_search
def test_search_finds_articles_by_their_words(downloaded):
    make_library(downloaded)
    [hit] = search("million announced", downloaded)
    assert (hit.title, hit.link) == ("Article 2", link(2))
    assert search("salmon", downloaded) == []


def test_searching_without_a_library_says_how_to_make_one(tmp_path, capsys):
    assert run_search("anything", tmp_path) == 1
    assert 'Make it with "pst library"' in capsys.readouterr().out


# --- Keeping it private ------------------------------------------------------------

PACKAGE = Path(public_spend_tracker_pipeline.__file__).parent

# The only modules that may read article text: the page reader itself, the
# library, and the command line that runs the library's commands.
MAY_READ_TEXT = {"transform/news_pages.py", "library.py", "cli.py"}

# What reading article text looks like in code.
TEXT_READERS = {"read_page", "make_library", "library_file", "search", "run_search"}


def imported_names(path: Path) -> set[str]:
    """Every module and name a Python file imports."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
    return names


def test_nothing_that_publishes_reads_article_text():
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE).as_posix()
        if relative in MAY_READ_TEXT:
            continue
        names = imported_names(path)
        assert "public_spend_tracker_pipeline.library" not in names, relative
        assert not names & TEXT_READERS, (relative, names & TEXT_READERS)
