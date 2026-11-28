"""Tests for reading Canada.ca news pages: their facts, and their text for the library.

The made-up page below follows the layout of real Canada.ca news releases
(November 2026), shortened.
"""

from public_spend_tracker_pipeline.transform.news_pages import read_page, read_page_facts

PAGE = b"""<!DOCTYPE html>
<html lang="en"><head>
<title>Canada takes next steps - Canada.ca</title>
<link rel="alternate" hreflang="en" href="https://www.canada.ca/en/department-finance/news/a.html"/>
<link rel="alternate" hreflang="fr" href="https://www.canada.ca/fr/ministere-finances/nouvelles/a.html"/>
<meta name="dcterms.title" content="Canada takes   next steps"/>
<meta name="dcterms.creator" content="Department of Finance Canada;Bank of Canada"/>
<meta name="dcterms.subject" title="gccore"
  content="Economics and Industry;Finance,Public finance;Women&#39;s health"/>
<meta name="dcterms.issued" title="W3CDTF" content="2026-11-19"/>
<meta name="dcterms.modified" title="W3CDTF" content="2026-11-20"/>
<meta name="dcterms.type" content="news releases"/>
<meta name="dcterms.minister" content="Hon. Jane Doe, P.C.,Hon. John Roe"/>
<script>var tracking = "not text";</script>
</head><body>
<nav>Menu item</nav>
<main role="main" property="mainContentOfPage">
  <hgroup><h1>Canada takes next steps</h1>
    <p class="gc-byline">From:
      <a href="/en/department-finance.html">Department of Finance Canada</a></p>
  </hgroup>
  <div><h2>News release</h2></div>
  <p class="teaser hidden">A hidden teaser.</p>
  <p>The Government of Canada announced
     <strong>$5 million</strong> today.<br>A second line.</p>
  <h2 class="wb-inv">Hidden heading</h2>
  <ul><li>First fact</li><li>Second fact</li></ul>
  <section><div><h2>Contacts</h2></div>
    <p>Jane Press<br>Office of the Minister<br>
       <a href="mailto:jane.press@example.gc.ca">jane.press@example.gc.ca</a></p>
  </section>
  <div class="news-tags"><span>Search for related information by keyword:</span> Finance</div>
  <section class="pagedetails"><h2>Page details</h2><p>Date modified: 2026-11-20</p></section>
</main>
<footer>Footer text</footer>
</body></html>
"""


def test_facts_come_from_the_metadata_tags():
    facts = read_page_facts(PAGE, "en")
    assert facts.title == "Canada takes next steps"
    assert facts.departments == ("Department of Finance Canada", "Bank of Canada")
    assert facts.type == "news releases"
    assert facts.topics == ("Economics and Industry", "Finance", "Public finance", "Women's health")
    assert facts.ministers == ("Hon. Jane Doe, P.C.", "Hon. John Roe")
    assert (facts.issued, facts.modified) == ("2026-11-19", "2026-11-20")
    assert facts.other_language_link == (
        "https://www.canada.ca/fr/ministere-finances/nouvelles/a.html"
    )


def test_the_other_language_link_depends_on_the_page_language():
    facts = read_page_facts(PAGE, "fr")
    assert facts.other_language_link == "https://www.canada.ca/en/department-finance/news/a.html"


def test_the_text_is_the_article_alone_and_stops_at_the_contacts():
    page = read_page(PAGE, "en")
    assert page.text.splitlines() == [
        "Canada takes next steps",
        "From: Department of Finance Canada",
        "News release",
        "The Government of Canada announced $5 million today.",
        "A second line.",
        "First fact",
        "Second fact",
    ]


def test_reading_facts_alone_collects_no_text():
    page = read_page(PAGE, "en")
    assert read_page_facts(PAGE, "en") == page.facts


def test_french_contacts_are_left_out_too():
    french = PAGE.replace(b"<h2>Contacts</h2>", b"<h2>Personnes-ressources</h2>")
    assert "jane.press" not in read_page(french, "fr").text


def test_a_page_without_tags_has_empty_facts():
    facts = read_page_facts(
        b"<!DOCTYPE html><html><body><main><p>Hi</p></main></body></html>", "en"
    )
    assert facts.title is None
    assert facts.departments == facts.topics == facts.ministers == ()
    assert facts.other_language_link is None
