"""Tests for the trade document extractors: Federal Register, Canada Gazette, US tariff schedule.

Everything runs offline: the extractors talk to small fakes of each site
(httpx.MockTransport) that serve made-up documents.
"""

import json
import zipfile
from datetime import date
from urllib.parse import parse_qs, urlparse

import httpx

from public_spend_tracker_pipeline.common.paths import (
    MANIFEST_FILE_NAME,
    complete_batches,
    complete_releases,
    raw_batch_folder,
    raw_release_folder,
    raw_table_folder,
)
from public_spend_tracker_pipeline.extract import canada_gazette, federal_register, usitc_hts
from public_spend_tracker_pipeline.extract.document_batches import DOCUMENTS_FILE_NAME

TODAY = date(2026, 11, 28)


def no_wait(seconds):
    """Stands in for time.sleep, so the tests run instantly."""


def batch_manifests(source, table, root):
    """Every complete batch's manifest, oldest first."""
    found = []
    for batch_id in complete_batches(raw_table_folder(source, table, root)):
        folder = raw_batch_folder(source, table, batch_id, root)
        found.append((folder, json.loads((folder / MANIFEST_FILE_NAME).read_text())))
    return found


# --- Federal Register -----------------------------------------------------------

XML_BASE = "https://www.federalregister.gov/documents/full_text/xml"


def fr_document(number, day, kind="Notice"):
    return {
        "document_number": number,
        "publication_date": day,
        "type": kind,
        "title": f"Document {number}",
        "full_text_xml_url": f"{XML_BASE}/{number}.xml",
    }


FR_DOCUMENTS = [
    fr_document("2026-0701", "2026-07-02", "Presidential Document"),
    fr_document("2026-0702", "2026-07-15"),
    fr_document("2026-1101", "2026-11-03"),
    {**fr_document("2026-1102", "2026-11-04"), "full_text_xml_url": None},  # no XML published
]


class FakeFederalRegister:
    """The API (filtered by date and by presidential vs agency search) and the XML files."""

    def __init__(self, documents, failing=(), web_page=()):
        self.documents = documents
        self.failing = set(failing)
        self.web_page = set(web_page)
        self.requests = []

    def handle(self, request):
        self.requests.append(str(request.url))
        if request.url.path.endswith("documents.json"):
            query = parse_qs(urlparse(str(request.url)).query)
            first = query["conditions[publication_date][gte]"][0]
            last = query["conditions[publication_date][lte]"][0]
            presidential = "conditions[type][]" in query
            results = [
                document
                for document in self.documents
                if first <= document["publication_date"] <= last
                and (document["type"] == "Presidential Document") == presidential
            ]
            body = {"count": len(results), "total_pages": 1, "results": results}
            return httpx.Response(200, json=body)
        number = request.url.path.rsplit("/", 1)[-1].removesuffix(".xml")
        if number in self.failing:
            return httpx.Response(500)
        if number in self.web_page:
            return httpx.Response(200, content=b"<!DOCTYPE html><html><title>Down</title></html>")
        return httpx.Response(200, content=f'<?xml version="1.0"?><DOC>{number}</DOC>'.encode())

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handle))

    def xml_requests(self):
        return [url for url in self.requests if url.endswith(".xml")]


def run_fr(server, root, monkeypatch, run_id, start=date(2026, 7, 1)):
    monkeypatch.setattr(federal_register, "TRADE_DOCUMENTS_START", start)
    return federal_register.extract_federal_register(
        server.client(), root, today=TODAY, run_id=run_id, wait=no_wait
    )


def test_months_split_a_range_into_calendar_months():
    assert federal_register.months(date(2026, 1, 15), date(2026, 3, 3)) == [
        (date(2026, 1, 15), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 3)),
    ]


def test_first_run_saves_each_months_list_and_documents(tmp_path, monkeypatch):
    server = FakeFederalRegister(FR_DOCUMENTS)
    result = run_fr(server, tmp_path, monkeypatch, "20261128-120000")

    assert result.status == "downloaded"
    manifests = batch_manifests("federal_register", "documents", tmp_path)
    # one batch per month with documents: July and November (Aug-Oct are empty, but listed)
    months_listed = sorted(listing["month"] for _, m in manifests for listing in m["listings"])
    assert months_listed == ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]
    saved = {d["document_number"]: d for _, m in manifests for d in m["documents"]}
    assert set(saved) == {"2026-0701", "2026-0702", "2026-1101"}  # 2026-1102 has no XML
    folder, july = next(
        (f, m) for f, m in manifests if m["documents"] and m["listings"][0]["month"] == "2026-07"
    )
    with zipfile.ZipFile(folder / DOCUMENTS_FILE_NAME) as zipped:
        assert sorted(zipped.namelist()) == ["2026-07-02_2026-0701.xml", "2026-07-15_2026-0702.xml"]
        assert zipped.read("2026-07-02_2026-0701.xml").startswith(b"<?xml")
    assert july["licence"].startswith("US government work")


def test_second_run_only_relists_recent_months_and_downloads_nothing_held(tmp_path, monkeypatch):
    server = FakeFederalRegister(FR_DOCUMENTS)
    run_fr(server, tmp_path, monkeypatch, "20261128-120000")
    server.requests.clear()

    result = run_fr(server, tmp_path, monkeypatch, "20261128-130000")

    assert result.status == "already_current"
    assert server.xml_requests() == []
    api_months = {parse_qs(urlparse(u).query)["conditions[publication_date][gte]"][0][:7]
                  for u in server.requests}  # fmt: skip
    assert api_months == {"2026-09", "2026-10", "2026-11"}  # July and August are old enough


def test_a_late_document_in_a_recent_month_is_picked_up(tmp_path, monkeypatch):
    server = FakeFederalRegister(FR_DOCUMENTS)
    run_fr(server, tmp_path, monkeypatch, "20261128-120000")
    server.documents = [*FR_DOCUMENTS, fr_document("2026-1103", "2026-11-20")]
    server.requests.clear()

    result = run_fr(server, tmp_path, monkeypatch, "20261128-130000")

    assert result.status == "downloaded"
    assert server.xml_requests() == [f"{XML_BASE}/2026-1103.xml"]


def test_failed_documents_are_retried_then_given_up(tmp_path, monkeypatch):
    server = FakeFederalRegister(FR_DOCUMENTS, failing={"2026-1101"}, web_page={"2026-0702"})
    for hour in range(4):
        run_fr(server, tmp_path, monkeypatch, f"20261128-1{hour}0000")
    tries = [u for u in server.xml_requests() if u.endswith(("2026-1101.xml", "2026-0702.xml"))]
    assert len(tries) == 2 * 3  # each tried in 3 runs, then left alone
    records = [d for _, m in batch_manifests("federal_register", "documents", tmp_path)
               for d in m["documents"] if d["document_number"] == "2026-0702"]  # fmt: skip
    assert {r["status"] for r in records} == {"failed"}
    assert records[0]["detail"] == "not XML"


# --- Canada Gazette -------------------------------------------------------------

GAZETTE = "https://gazette.gc.ca/rp-pr"


def page(*links):
    anchors = "".join(f'<a href="{link}">x</a>' for link in links)
    return f"<!DOCTYPE html><html><body>{anchors}</body></html>".encode()


class FakeGazette:
    """Yearly indexes, issue tables of contents and pages for Part II of 2025."""

    def __init__(self, failing=()):
        self.failing = set(failing)
        self.requests = []
        issue = f"{GAZETTE}/p2/2025/2025-03-12/html/index-eng.html"
        extra = f"{GAZETTE}/p2/2025/2025-03-14-x1/html/index-eng.html"
        self.pages = {
            f"{GAZETTE}/p1/2025/index-eng.html": page(),
            f"{GAZETTE}/p2/2025/index-eng.html": page(issue, extra, "/rp-pr/p2/2025/a-eng.html"),
            issue: page("./sor-dors66-eng.html", "./notice-eng.html#n1", "./notice-eng.html#n2",
                        "./index-eng.html", "https://www.canada.ca/", "../../2024/x-eng.html"),
            extra: page("sor-dors95-eng.html"),
            f"{GAZETTE}/p2/2025/2025-03-12/html/sor-dors66-eng.html": page(),
            f"{GAZETTE}/p2/2025/2025-03-12/html/notice-eng.html": page(),
            f"{GAZETTE}/p2/2025/2025-03-14-x1/html/sor-dors95-eng.html": page(),
        }  # fmt: skip

    def handle(self, request):
        url = str(request.url)
        self.requests.append(url)
        if url in self.failing or url not in self.pages:
            return httpx.Response(404 if url not in self.failing else 500)
        return httpx.Response(200, content=self.pages[url])

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handle))


def run_gazette(server, root, monkeypatch, run_id, today):
    monkeypatch.setattr(canada_gazette, "TRADE_DOCUMENTS_START", date(2025, 1, 1))
    return canada_gazette.extract_canada_gazette(
        server.client(), root, today=today, run_id=run_id, wait=no_wait
    )


def test_gazette_saves_contents_and_each_page_once(tmp_path, monkeypatch):
    server = FakeGazette()
    result = run_gazette(server, tmp_path, monkeypatch, "20251201-120000", date(2025, 12, 1))

    assert result.status == "downloaded"
    names = []
    for folder, manifest in batch_manifests("canada_gazette", "issues", tmp_path):
        if manifest["documents_file"]:
            names += zipfile.ZipFile(folder / DOCUMENTS_FILE_NAME).namelist()
    assert sorted(names) == [
        "p2/2025-03-12/index-eng.html",
        "p2/2025-03-12/notice-eng.html",  # two anchors, one page
        "p2/2025-03-12/sor-dors66-eng.html",
        "p2/2025-03-14-x1/index-eng.html",
        "p2/2025-03-14-x1/sor-dors95-eng.html",
    ]


def test_gazette_second_run_next_year_downloads_nothing(tmp_path, monkeypatch):
    server = FakeGazette()
    run_gazette(server, tmp_path, monkeypatch, "20251201-120000", date(2025, 12, 1))
    server.pages[f"{GAZETTE}/p1/2026/index-eng.html"] = page()
    server.pages[f"{GAZETTE}/p2/2026/index-eng.html"] = page()
    server.requests.clear()

    result = run_gazette(server, tmp_path, monkeypatch, "20260301-120000", date(2026, 3, 1))

    assert all("/2025/" not in url for url in server.requests)  # 2025 is done
    assert result.status == "downloaded"  # only the new 2026 indexes were stored


def test_gazette_failed_page_is_tried_again(tmp_path, monkeypatch):
    broken = f"{GAZETTE}/p2/2025/2025-03-12/html/notice-eng.html"
    server = FakeGazette(failing={broken})
    run_gazette(server, tmp_path, monkeypatch, "20251201-120000", date(2025, 12, 1))
    server.failing.clear()
    server.requests.clear()

    run_gazette(server, tmp_path, monkeypatch, "20251201-130000", date(2025, 12, 1))

    assert broken in server.requests
    assert f"{GAZETTE}/p2/2025/2025-03-12/html/sor-dors66-eng.html" not in server.requests


# --- US tariff schedule ---------------------------------------------------------

RELEASE_LIST = [
    {"name": "2017HTSARev5", "releaseStartDate": "11/01/2017", "releaseEndDate": "12/29/2017"},
    {"name": "2018BasicEdition", "releaseStartDate": "12/29/2017", "releaseEndDate": "02/07/2018"},
    {"name": "NTE", "releaseStartDate": "10/30/2017", "releaseEndDate": "12/21/2017"},
    {"name": "2026HTSRev23", "releaseStartDate": "11/10/2026", "releaseEndDate": None},
]


class FakeUsitc:
    def __init__(self, not_pdf=()):
        self.not_pdf = set(not_pdf)
        self.requests = []

    def handle(self, request):
        self.requests.append(str(request.url))
        if request.url.path.endswith("releaseList"):
            return httpx.Response(200, json=RELEASE_LIST)
        release = request.url.params["release"]
        if release in self.not_pdf:
            return httpx.Response(200, content=b"<html><title>Error</title></html>")
        return httpx.Response(200, content=b"%PDF-1.6 " + release.encode())

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handle))


def test_releases_wanted_keeps_those_in_effect_since_the_start():
    wanted = usitc_hts.releases_wanted(json.dumps(RELEASE_LIST).encode(), date(2018, 1, 1), TODAY)
    assert [release["name"] for release in wanted] == ["2018BasicEdition", "2026HTSRev23"]


def test_each_release_is_stored_under_its_start_date(tmp_path, monkeypatch):
    monkeypatch.setattr(usitc_hts, "TRADE_DOCUMENTS_START", date(2018, 1, 1))
    server = FakeUsitc()
    results = usitc_hts.extract_usitc_hts(server.client(), tmp_path, today=TODAY)

    assert [r.status for r in results] == ["downloaded", "downloaded", "downloaded"]
    folder = raw_release_folder("usitc_hts", "chapter_99", date(2026, 11, 10), tmp_path)
    manifest = json.loads((folder / MANIFEST_FILE_NAME).read_text())
    assert manifest["hts_release"] == "2026HTSRev23" and manifest["hts_release_end"] is None
    assert (folder / "chapter_99.pdf").read_bytes().startswith(b"%PDF")

    server.requests.clear()
    usitc_hts.extract_usitc_hts(server.client(), tmp_path, today=TODAY)
    assert all("filename=Chapter" not in url for url in server.requests)  # nothing new


def test_a_web_page_instead_of_a_pdf_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(usitc_hts, "TRADE_DOCUMENTS_START", date(2018, 1, 1))
    server = FakeUsitc(not_pdf={"2018BasicEdition"})
    results = usitc_hts.extract_usitc_hts(server.client(), tmp_path, today=TODAY)

    assert [r.status for r in results] == ["downloaded", "failed", "downloaded"]
    stored = complete_releases(raw_table_folder("usitc_hts", "chapter_99", tmp_path))
    assert stored == [date(2026, 11, 10)]


def test_french_links_on_an_english_contents_page_are_read_as_english():
    from datetime import date

    from public_spend_tracker_pipeline.extract.canada_gazette import Issue, issue_pages

    base = "https://gazette.gc.ca/rp-pr/p2/2026/2026-06-03/html/"
    issue = Issue(2, date(2026, 6, 3), "2026-06-03", base + "index-eng.html")
    page = b'<html><a href="sor-dors82-fra.html">x</a><a href="index-fra.html">fr</a></html>'
    assert issue_pages(page, issue) == [base + "sor-dors82-eng.html"]
