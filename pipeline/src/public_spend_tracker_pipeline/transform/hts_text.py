"""The text of a US tariff schedule PDF, read once and then kept in the research cache.

USITC publishes Chapter 99 only as a PDF. Its text is read with macOS's own
PDF reader (PDFKit), through osascript, which keeps the reading order the
list rules in transform/hts_lists.py were written for (checked against every
release from 2018 to 2026). Reading one PDF takes 5 to 20 seconds, so the text
is saved in the research cache under the PDF's fingerprint (paths.cache_file)
and every later build reads the saved text instead.

This only runs on a Mac, like the rest of the research build (it is never run
by GitHub). On another system it stops with a clear message.
"""

from __future__ import annotations

import platform
import subprocess
import tempfile
from pathlib import Path

from public_spend_tracker_pipeline.common.paths import cache_file
from public_spend_tracker_pipeline.common.settings import HTS_TEXT_CACHE

# Reads every page's text with PDFKit and writes it out, each page after a
# "<<<PAGE n>>>" marker line. Run with: osascript -l JavaScript -e <script> pdf out
PDFKIT_SCRIPT = """
ObjC.import('PDFKit');
function run(argv) {
  const doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
  if (doc.isNil()) { throw new Error('not a readable PDF: ' + argv[0]); }
  const pages = [];
  for (let i = 0; i < doc.pageCount; i++) {
    pages.push('<<<PAGE ' + (i + 1) + '>>>\\n' + ObjC.unwrap(doc.pageAtIndex(i).string));
  }
  $.NSString.alloc.initWithUTF8String(pages.join('\\n'))
    .writeToFileAtomicallyEncodingError(argv[1], true, $.NSUTF8StringEncoding, null);
  return doc.pageCount;
}
"""
TEXT_SUFFIX = ".txt"
SECONDS_ALLOWED = 600


class PdfTextError(Exception):
    """A PDF's text could not be read."""


def read_pdf_text(pdf: Path, out: Path) -> None:
    """Read a PDF's text with PDFKit into out. Raises PdfTextError if it cannot."""
    if platform.system() != "Darwin":
        raise PdfTextError("reading the tariff schedule PDFs needs macOS (PDFKit)")
    try:
        subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", PDFKIT_SCRIPT, str(pdf), str(out)],
            check=True,
            capture_output=True,
            timeout=SECONDS_ALLOWED,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        detail = getattr(error, "stderr", b"") or b""
        raise PdfTextError(f"{pdf}: {detail.decode(errors='replace').strip() or error}") from None


def cached_pdf_text(pdf: Path, sha256: str, root: Path) -> str:
    """A PDF's text, from the research cache, reading the PDF first if it is not cached.

    sha256 is the PDF's fingerprint from its download manifest; root is the
    research folder.
    """
    cached = cache_file(HTS_TEXT_CACHE, sha256, TEXT_SUFFIX, root)
    if not cached.is_file():
        cached.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cached.parent) as temp:
            out = Path(temp) / cached.name
            read_pdf_text(pdf, out)
            out.replace(cached)  # only a complete text ever appears in the cache
    return cached.read_text(encoding="utf-8")
