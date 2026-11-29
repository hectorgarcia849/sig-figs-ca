"""The product lists in Chapter 99 of the US tariff schedule, read from its text.

Each tariff action in Chapter 99 lists the products it covers in a U.S. note,
for example "The rates of duty set forth in heading 9903.81.90 apply to all
imported derivative iron or steel products that are classified in the following
subheadings of the HTSUS: 7216.91.0010; 7301.20.10; ...". The PDF's text comes
out with the note's numbering jumbled (subdivision letters are pulled away from
their sentences), but each list's opening sentence stays intact and right
before its codes. So each list is found by its opening sentence (LIST_RULES)
and runs until the next sentence that starts something else.

The 2026 metals regime (U.S. note 16(c), from April 2026) has titled lists
instead: "(i) Articles of aluminum:", "(ii) Derivative aluminum articles:", ...
(METALS_2026_LISTS).

These rules were checked against every release from 2018 to 2026: each list
appears when its action took effect, and its contents match the proclamations'
annexes where those were checked page by page. If USITC rewords a sentence, a
list stops being found; the research build's checks on the model tables catch
that (a list missing while its action is in force).

Codes are kept as written: 4-digit headings (7206), 6-digit (7302.10), 8-digit
(7208.10.15) or 10-digit statistical numbers (7216.91.0010). Chapter 99's own
headings (9903...) are left out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# A tariff code anywhere in a line: 7302.10, 7208.10.15 or 7216.91.0010.
CODE_IN_TEXT = re.compile(r"(?<![\d.])(\d{4}\.\d{2}(?:\.\d{2}(?:\d{2})?)?)(?![\d])")
# A line that is just a code, including a 4-digit heading such as "7206".
CODE_LINE = re.compile(r"^\d{4}(\.\d{2}(\.\d{2}(\d{2})?)?)?$")
# Page headers and footers repeated on every page.
PAGE_FURNITURE = re.compile(
    r"^(<<<PAGE|Harmonized Tariff|Annotated for|XXII$|99 - III|U\.S\. Notes)"
)
COMPILERS_NOTE = re.compile(r"\[Compiler.s note:[^\]]*\]?")
# Sentences that start something other than more of the current list.
NEXT_SENTENCE = re.compile(
    r"^(\(\w{1,5}\)\s*)*(The rates? of duty|Any importer|Any reference above|Except (as|for)"
    r"|For (goods|subheadings|purposes|the purposes)|No claim|Goods for which|All antidumping"
    r"|The additional|Entries of|Any (automotive|product|article)|If an article"
    r"|Headings? 9903\.\d\d\.\d\d (appl|provide|set|and)|Heading 9903|Subheading 9903"
    r"|Products (of|that)|Articles (of|the)|\(\d\) Heading|\(\w{1,5}\)\s+As provided in heading)"
)
# A list stops being read this many lines after its opening sentence if no
# code has turned up by then (the sentence was not followed by a list).
LINES_TO_FIRST_CODE = 400
# The 2026 metals lists are within this many lines of their opening sentence.
METALS_2026_SPAN = 2500
CHAPTER_99 = "99"


@dataclass(frozen=True)
class ListRule:
    """How to find one list: its ID, its opening sentence, and (if needed) where it ends.

    list_id   Our ID for the list, e.g. "s232_steel_deriv_m".
    heading   The Chapter 99 heading(s) the list belongs to, as text.
    opens     A regular expression for its opening sentence (it may wrap onto
              the next line).
    ends      A regular expression for the sentence after it, when the usual
              NEXT_SENTENCE would end it too early or too late.
    """

    list_id: str
    heading: str
    opens: str
    ends: str | None = None


LIST_RULES: tuple[ListRule, ...] = (
    ListRule(
        "s232_steel_deriv_l", "9903.81.89", r"rates of duty set forth in heading 9903\.81\.89 apply"
    ),
    ListRule(
        "s232_steel_deriv_m", "9903.81.90", r"rates of duty set forth in heading 9903\.81\.90 apply"
    ),
    ListRule(
        "s232_steel_deriv_n",
        "9903.81.91",
        r"rates of duty in heading 9903\.81\.91 apply",
        r"^(\(\w{1,5}\)\s*)*(Except as provided in heading 9903\.96|The rates of duty|Any importer"
        r"|Headings 9903\.81\.9)",
    ),
    ListRule(
        "s232_alum_deriv_i", "9903.85.04", r"rates of duty set forth in heading 9903\.85\.04 apply"
    ),
    ListRule(
        "s232_alum_deriv_j", "9903.85.07", r"rates of duty set forth in heading 9903\.85\.07 apply"
    ),
    ListRule(
        "s232_alum_deriv_k",
        "9903.85.08",
        r"rates of duty in heading 9903\.85\.08 apply",
        r"^(\(\w{1,5}\)\s*)*(The rates of duty|Any importer|Headings? 9903\.85\.(09|1))",
    ),
    ListRule(
        "s232_copper_2025", "9903.78.01", r"rates of duty set forth in heading 9903\.78\.01 apply"
    ),
    ListRule(
        "s232_autos_vehicles", "9903.94.01", r"rates of duty set forth in headings 9903\.94\.01"
    ),
    ListRule(
        "s232_autos_parts",
        "9903.94.05",
        r"rates of duty set forth in heading 9903\.94\.05(,| appl)",
    ),
    ListRule(
        "s232_lumber_softwood",
        "9903.76.01",
        r"rates of duty set forth in heading 9903\.76\.01 apply",
    ),
    ListRule(
        "s232_lumber_upholstered", "9903.76.02", r"rates of duty set forth in headings 9903\.76\.02"
    ),
    ListRule(
        "s232_lumber_cabinets", "9903.76.03", r"rates of duty set forth in headings 9903\.76\.03"
    ),
    ListRule(
        "s232_mhdv_vehicles",
        "9903.74.01",
        r"rate of duty set forth in heading 9903\.74\.01 applies",
        r"^(\(\w{1,5}\)\s*)*(Heading 9903\.74\.02|The rates? of duty|Any)",
    ),
    ListRule("s232_mhdv_buses", "9903.74.02", r"Heading 9903\.74\.02 applies to buses"),
    ListRule(
        "s232_mhdv_parts", "9903.74.08", r"rates of duty set forth in heading 9903\.74\.08 appl"
    ),
    ListRule(
        "s232_semiconductors", "9903.79.01", r".semiconductor articles. refers to imported products"
    ),
    ListRule(
        "s232_pharma",
        "9903.04.60",
        r"\(c\) The headings provided in subdivision \(a\) of this note and the defined terms",
    ),
    ListRule(
        "s122_exempt_annex_ii",
        "9903.03.03",
        r"additional duty imposed by heading 9903\.03\.01 shall not apply to articles the",
        r"^\((iii|iv)\) As provided",
    ),
    ListRule(
        "s122_exempt_particular",
        "9903.03.04",
        r"additional duty imposed by heading 9903\.03\.01 shall not apply to the following",
        r"^\((iv|v)\) As provided",
    ),
    ListRule(
        "uas_1_aircraft_docking",
        "9903.08.21",
        r"^\(1\) Unmanned aircraft, docking stations",
        r"^\(2\) Parts or components",
    ),
    ListRule(
        "uas_2_parts_over_25kg",
        "9903.08.21",
        r"^\(2\) Parts or components for use in or with an unmanned",
        r"^\(3\) Unmanned aircraft with thermal",
    ),
    ListRule(
        "uas_3_thermal",
        "9903.08.21",
        r"^\(3\) Unmanned aircraft with thermal imaging",
        r"^\(4\) Unmanned aircraft without",
    ),
    ListRule(
        "uas_4_non_thermal",
        "9903.08.22",
        r"^\(4\) Unmanned aircraft without thermal imaging",
        r"^Headings 9903\.08\.23",
    ),
    ListRule(
        "s338_alcohol",
        "9903.03.12",
        r"Heading 9903\.03\.12 applies to articles classifiable",
        r"^\(2\) Heading 9903\.03\.13",
    ),
    ListRule(
        "s338_dairy",
        "9903.03.13",
        r"Heading 9903\.03\.13 applies to articles classifiable",
        r"^\(3\) Heading 9903\.03\.14",
    ),
    ListRule(
        "s338_motor_vehicles",
        "9903.03.14",
        r"Heading 9903\.03\.14 applies to articles classifiable",
        r"^\(c\) As provided",
    ),
    ListRule(
        "s338_civil_aircraft_exempt",
        "9903.03.16",
        r"As provided in heading 9903\.03\.16, the additional duties imposed by headings "
        r"9903\.03\.12",
        r"^\d{2}\.$|^\(e\)",
    ),
)

# The 2026 metals lists (U.S. note 16(c)): their titles and our IDs.
METALS_2026_OPENS = r"Headings 9903\.82\.02.9903\.82\.\d\d apply to the full customs value"
METALS_2026_ENDS = (
    r"^(\(\w{1,5}\)\s*)*Headings 9903\.82\.04 and 9903\.82\.05 apply|^\(d\)\s+Headings"
)
METALS_2026_LISTS: tuple[tuple[str, str, str], ...] = (
    ("(i) Articles of aluminum:", "m26_i_aluminum", "9903.82.02"),
    ("(ii) Derivative aluminum articles:", "m26_ii_derivative_aluminum", "9903.82.02"),
    ("(iii) Articles of steel:", "m26_iii_steel", "9903.82.02"),
    ("(iv) Derivative steel articles:", "m26_iv_derivative_steel", "9903.82.02"),
    ("(v) Articles of copper:", "m26_v_copper", "9903.82.02"),
    ("(vi) Derivative aluminum articles:", "m26_vi_derivative_aluminum", "9903.82.09"),
    ("(vii) Derivative steel articles", "m26_vii_derivative_steel", "9903.82.09"),
    ("(viii) Articles of copper:", "m26_viii_copper", "9903.82.09"),
    ("(ix) Derivative aluminum articles:", "m26_ix_derivative_aluminum", "9903.82.10"),
    ("(x) Derivative steel articles:", "m26_x_derivative_steel", "9903.82.10"),
    ("(xi) Derivative steel articles:", "m26_xi_derivative_steel", "9903.82.09"),
)


@dataclass(frozen=True)
class ListedCode:
    """One code in one list, in the order the list gives it (position starts at 1)."""

    list_id: str
    heading: str
    code: str
    position: int


def _codes_in_line(line: str) -> list[str]:
    """The tariff codes in one line of a list, leaving out Chapter 99's own headings."""
    if PAGE_FURNITURE.match(line):
        return []
    codes = [
        code
        for code in CODE_IN_TEXT.findall(COMPILERS_NOTE.sub("", line))
        if not code.startswith(CHAPTER_99)
    ]
    if CODE_LINE.match(line) and len(line) == 4:  # a 4-digit heading on its own line
        codes.append(line)
    return codes


def _find_opening(lines: list[str], opens: re.Pattern) -> int | None:
    """The line where a list's opening sentence starts (it may wrap onto the next line)."""
    for i in range(len(lines) - 1):
        joined = f"{lines[i]} {lines[i + 1]}"
        if opens.search(joined) and (opens.search(lines[i]) or not opens.search(lines[i + 1])):
            return i
    return None


def _read_rule(lines: list[str], rule: ListRule) -> list[str]:
    """The codes of one list, or [] if its opening sentence is not in the text."""
    start = _find_opening(lines, re.compile(rule.opens))
    if start is None:
        return []
    ends = re.compile(rule.ends) if rule.ends else NEXT_SENTENCE
    codes: list[str] = []
    for i in range(start, len(lines)):
        line = lines[i]
        if i > start + 1 and not CODE_LINE.match(line):
            if ends.match(line) or (rule.ends is None and NEXT_SENTENCE.match(line)):
                break
        if i > start + LINES_TO_FIRST_CODE and not codes:
            break
        codes += _codes_in_line(line)
    return codes


def _read_metals_2026(lines: list[str]) -> dict[tuple[str, str], list[str]]:
    """The 2026 metals lists, by (list ID, heading); {} before the 2026 regime."""
    start = next((i for i, line in enumerate(lines) if re.search(METALS_2026_OPENS, line)), None)
    if start is None:
        return {}
    ends = re.compile(METALS_2026_ENDS)
    found: dict[tuple[str, str], list[str]] = {}
    current: tuple[str, str] | None = None
    for line in lines[start : start + METALS_2026_SPAN]:
        if ends.match(line):
            break
        title = next(
            ((list_id, heading) for label, list_id, heading in METALS_2026_LISTS if label in line),
            None,
        )
        if title:
            current = title
            found.setdefault(current, [])
            tail = line.split(":")[-1].strip()
            if CODE_LINE.match(tail):
                found[current].append(tail)
            continue
        if current is None or PAGE_FURNITURE.match(line):
            continue
        if CODE_LINE.match(line):
            found[current].append(line)
        else:
            words = line.split()
            # a code that ended up after displaced subdivision letters: "16. (a) (b) (c) 7604"
            if (
                words
                and CODE_LINE.match(words[-1])
                and re.match(r"^(\d+\.\s*)?(\([a-z0-9]+\)\s*)+\S+$", line)
            ):
                found[current].append(words[-1])
    return found


def read_lists(text: str) -> list[ListedCode]:
    """Every list found in one release's Chapter 99 text, each code once per list."""
    lines = [line.strip() for line in text.splitlines()]
    by_list: dict[tuple[str, str], list[str]] = {}
    for rule in LIST_RULES:
        codes = _read_rule(lines, rule)
        if codes:
            by_list[(rule.list_id, rule.heading)] = codes
    by_list.update(_read_metals_2026(lines))
    listed = []
    for (list_id, heading), codes in by_list.items():
        seen: set[str] = set()
        for code in codes:
            if code not in seen:
                seen.add(code)
                listed.append(ListedCode(list_id, heading, code, len(seen)))
    return listed
