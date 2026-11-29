"""Read the cells of an Excel (.xlsx) file, with nothing but Python's standard library.

An .xlsx file is a zip of XML files: one per sheet, plus a shared list of the
text that cells point to. This reads each sheet's rows as lists of cell text,
which is all the research sources need (CBP's energy lists). Numbers come back
as written in the file (e.g. "2504105000"); dates as Excel day numbers.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
import zipfile
from pathlib import Path

SHEET_NAMESPACE = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELATIONSHIP_NAMESPACE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NAMES = {"m": SHEET_NAMESPACE, "r": RELATIONSHIP_NAMESPACE}
SHARED_TEXT = "xl/sharedStrings.xml"


def _column_number(cell_reference: str) -> int:
    """The column of a cell reference, counting from 0: "A7" -> 0, "C7" -> 2, "AA1" -> 26."""
    letters = re.match(r"[A-Z]+", cell_reference).group(0)
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord("A") + 1
    return number - 1


def _text(element: ElementTree.Element) -> str:
    """All the text inside an element (rich text is split into pieces)."""
    return "".join(piece.text or "" for piece in element.iter(f"{{{SHEET_NAMESPACE}}}t"))


def read_sheets(path: Path) -> dict[str, list[list[str]]]:
    """Every sheet of an .xlsx file, by name: a list of rows, each a list of cell text."""
    with zipfile.ZipFile(path) as archive:
        shared = []
        if SHARED_TEXT in archive.namelist():
            root = ElementTree.fromstring(archive.read(SHARED_TEXT))
            shared = [_text(item) for item in root.findall("m:si", NAMES)]
        workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
        links = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {link.get("Id"): link.get("Target") for link in links}
        sheets = {}
        for sheet in workbook.find("m:sheets", NAMES):
            target = targets[sheet.get(f"{{{RELATIONSHIP_NAMESPACE}}}id")].lstrip("/")
            target = target if target.startswith("xl/") else f"xl/{target}"
            rows = []
            for row in ElementTree.fromstring(archive.read(target)).iter(
                f"{{{SHEET_NAMESPACE}}}row"
            ):
                cells: dict[int, str] = {}
                for cell in row.findall("m:c", NAMES):
                    value = cell.find("m:v", NAMES)
                    kind = cell.get("t")
                    if kind == "s" and value is not None:
                        text = shared[int(value.text)]
                    elif kind == "inlineStr":
                        text = _text(cell)
                    else:
                        text = value.text if value is not None and value.text else ""
                    cells[_column_number(cell.get("r"))] = text
                rows.append([cells.get(i, "") for i in range(max(cells, default=-1) + 1)])
            sheets[sheet.get("name")] = rows
    return sheets
