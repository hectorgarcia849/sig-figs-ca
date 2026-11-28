"""Read a downloaded Canada.ca news page: its facts, and (for the private library) its text.

Every Canada.ca article page describes itself in metadata tags, for example:

    <meta name="dcterms.title"   content="Canada takes next steps in ...">
    <meta name="dcterms.creator" content="Department of Finance Canada">
    <meta name="dcterms.type"    content="news releases">
    <meta name="dcterms.subject" content="Economics and Industry;Finance;Public finance">
    <meta name="dcterms.minister" content="Hon. Marjorie Michel,Hon. Rechie Valdez">
    <meta name="dcterms.issued"  content="2026-11-19">
    <link rel="alternate" hreflang="fr" href="https://www.canada.ca/fr/...">

read_page_facts() reads only those: it is what the build uses, so the build
never handles an article's text. read_page() also reads the text, for the
private library (library.py) and nothing else.

The text is the article itself, from the page's main content, one line per
heading, paragraph or list item. Left out: the page's menus and footer (they
are outside the main content), hidden text, the keyword tags, the "Page
details" box, and everything from the "Contacts" heading on: media contacts are
named people with phone numbers and email addresses, which we do not keep.

A tag a page lacks is left empty: older pages are not all described alike.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser

# The metadata tags we read, by their name on the page.
TITLE_TAG = "dcterms.title"
DEPARTMENT_TAG = "dcterms.creator"
TYPE_TAG = "dcterms.type"
TOPICS_TAG = "dcterms.subject"
MINISTER_TAG = "dcterms.minister"
ISSUED_TAG = "dcterms.issued"
MODIFIED_TAG = "dcterms.modified"
METADATA_PREFIX = "dcterms."

# How a page names the same article in another language.
ALTERNATE_LINK = "alternate"

# Several departments, topics or ministers are written in one tag:
#   departments  "Health Canada;Public Health Agency of Canada"
#   topics       "Health and Safety;Health,Health impact;Research" (groups split
#                by ";", terms within a group by ",")
#   ministers    "Hon. Marjorie Michel,Hon. Rechie Valdez": split only at a
#                comma with no space after it, so a name written
#                "Hon. Jane Doe, P.C." stays whole.
DEPARTMENT_SEPARATOR = re.compile(r";")
TOPIC_SEPARATOR = re.compile(r"[;,]")
MINISTER_SEPARATOR = re.compile(r",(?=\S)")

# The element holding the page's main content.
MAIN_TAG = "main"

# Elements whose contents are never text: code, styles, and elements with
# these classes (hidden text, keyword tags, the "Page details" box).
NON_TEXT_TAGS = frozenset({"script", "style", "noscript", "template", "svg"})
NON_TEXT_CLASSES = frozenset({"hidden", "wb-inv", "news-tags", "pagedetails"})

# Elements that start a new line of text.
HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
LINE_TAGS = HEADING_TAGS | frozenset(
    {"p", "li", "div", "section", "blockquote", "tr", "dt", "dd", "figcaption", "hgroup"}
)
LINE_BREAK_TAG = "br"

# Elements that have no closing tag, so never contain anything.
EMPTY_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
                        "meta", "source", "track", "wbr"})  # fmt: skip

# Headings where an article's contact details start, in English and French.
# The text stops there.
CONTACTS_HEADINGS = frozenset({"contact", "contacts", "personne-ressource", "personnes-ressources"})


@dataclass(frozen=True)
class PageFacts:
    """What a page says about itself. Anything the page does not say is None or empty.

    issued and modified are dates as the page writes them, e.g. "2026-11-19".
    other_language_link  The same article in the other official language.
    """

    title: str | None
    departments: tuple[str, ...]
    type: str | None
    topics: tuple[str, ...]
    ministers: tuple[str, ...]
    issued: str | None
    modified: str | None
    other_language_link: str | None


@dataclass(frozen=True)
class Page:
    """A page's facts and its article text (one line per heading, paragraph or list item)."""

    facts: PageFacts
    text: str


def read_page_facts(page: bytes, language: str) -> PageFacts:
    """What a page says about itself, without reading its text.

    language is the page's own language ("en" or "fr"), to tell its link to
    the other language apart.
    """
    reader = _PageReader(with_text=False)
    reader.read(page)
    return reader.facts(language)


def read_page(page: bytes, language: str) -> Page:
    """A page's facts and its article text. Only for the private library."""
    reader = _PageReader(with_text=True)
    reader.read(page)
    return Page(reader.facts(language), reader.text())


def _split(value: str | None, separator: re.Pattern) -> tuple[str, ...]:
    """The parts of a tag holding several values, tidied, in order, without repeats."""
    if not value:
        return ()
    parts = (" ".join(part.split()) for part in separator.split(value))
    return tuple(dict.fromkeys(part for part in parts if part))


class _PageReader(HTMLParser):
    """Reads a page once, collecting its metadata tags and, if asked, its text.

    Text is collected only inside the main content, outside any element that
    holds no text (see NON_TEXT_TAGS and NON_TEXT_CLASSES), and only until a
    contacts heading.
    """

    def __init__(self, with_text: bool) -> None:
        super().__init__(convert_charrefs=True)  # turns &#39; and the like into characters
        self.with_text = with_text
        self.metadata: dict[str, str] = {}
        self.alternates: dict[str, str] = {}
        self.lines: list[str] = []
        self.current: list[str] = []
        self.main_depth = 0  # how many <main> elements we are inside
        self.skipped_tag: str | None = None  # the element whose contents we are skipping
        self.skipped_depth = 0  # how deep inside elements of that name we are
        self.heading_start: int | None = None  # where the current heading's line starts
        self.stopped = False  # reached the contacts

    def read(self, page: bytes) -> None:
        self.feed(page.decode("utf-8", errors="replace"))
        self.close()
        self._end_line()

    # --- Metadata ---------------------------------------------------------------

    def facts(self, language: str) -> PageFacts:
        tags = self.metadata
        others = [link for lang, link in self.alternates.items() if lang != language]
        return PageFacts(
            title=_tidy(tags.get(TITLE_TAG)),
            departments=_split(tags.get(DEPARTMENT_TAG), DEPARTMENT_SEPARATOR),
            type=_tidy(tags.get(TYPE_TAG)),
            topics=_split(tags.get(TOPICS_TAG), TOPIC_SEPARATOR),
            ministers=_split(tags.get(MINISTER_TAG), MINISTER_SEPARATOR),
            issued=_tidy(tags.get(ISSUED_TAG)),
            modified=_tidy(tags.get(MODIFIED_TAG)),
            other_language_link=others[0] if others else None,
        )

    def _read_metadata(self, tag: str, attributes: dict[str, str]) -> None:
        name = attributes.get("name", "")
        if tag == "meta" and name.startswith(METADATA_PREFIX):
            self.metadata.setdefault(name, attributes.get("content", ""))
        elif tag == "link" and attributes.get("rel") == ALTERNATE_LINK:
            language, link = attributes.get("hreflang"), attributes.get("href")
            if language and link:
                self.alternates.setdefault(language, link)

    # --- Text -------------------------------------------------------------------

    def text(self) -> str:
        return "\n".join(self.lines)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {name: value or "" for name, value in attrs}
        self._read_metadata(tag, attributes)
        if not self.with_text:
            return
        if tag == MAIN_TAG:
            self.main_depth += 1
        if self.skipped_tag is not None:
            if tag == self.skipped_tag:
                self.skipped_depth += 1
            return
        if tag not in EMPTY_TAGS and _holds_no_text(tag, attributes):
            self.skipped_tag, self.skipped_depth = tag, 1
            return
        if tag in LINE_TAGS or tag == LINE_BREAK_TAG:
            self._end_line()
        if tag in HEADING_TAGS:
            self.heading_start = len(self.lines)

    def handle_endtag(self, tag: str) -> None:
        if not self.with_text:
            return
        if self.skipped_tag is not None:
            if tag == self.skipped_tag:
                self.skipped_depth -= 1
                if self.skipped_depth == 0:
                    self.skipped_tag = None
            return
        if tag in LINE_TAGS:
            self._end_line()
        if tag in HEADING_TAGS and self.heading_start is not None:
            heading = " ".join(self.lines[self.heading_start :]).strip().lower()
            if heading in CONTACTS_HEADINGS:
                del self.lines[self.heading_start :]
                self.stopped = True
            self.heading_start = None
        if tag == MAIN_TAG:
            self.main_depth = max(0, self.main_depth - 1)

    def handle_data(self, data: str) -> None:
        if self.with_text and self.main_depth and self.skipped_tag is None and not self.stopped:
            self.current.append(data)

    def _end_line(self) -> None:
        line = " ".join("".join(self.current).split())
        if line:
            self.lines.append(line)
        self.current = []


def _holds_no_text(tag: str, attributes: dict[str, str]) -> bool:
    """Whether an element's contents are never article text."""
    classes = set(attributes.get("class", "").split())
    return tag in NON_TEXT_TAGS or bool(classes & NON_TEXT_CLASSES)


def _tidy(value: str | None) -> str | None:
    """A tag's value with spaces tidied; None if it is missing or blank."""
    tidied = " ".join((value or "").split())
    return tidied or None
