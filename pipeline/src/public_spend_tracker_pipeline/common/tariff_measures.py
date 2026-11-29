"""The tariff measure registry: every tariff on Canadian goods, and every Canadian counter-tariff.

A reviewed settings file, like settings.py. The downloads (Federal Register,
Canada Gazette, the US tariff schedule, CBP's lists) hold the raw facts:
documents and lists of product codes. They do not say which facts make up a
tariff on Canadian goods. This file does, one entry per measure:

    what the measure is, and the act it was made under
    the documents that imposed, changed or ended it (checked against the downloads)
    when it applied to Canada, and its rate for Canada, period by period
    which product lists it covers: a list in the US tariff schedule's Chapter 99,
        a schedule of a Gazette order, a CBP list, or codes written out here when
        the law gives them only in words (e.g. the 2018 steel definition)

The research build (transform/model_tariffs.py) reads this file and the
downloaded tables and makes tariff_measures, tariff_measure_documents and
tariff_product_spells. Its checks stop the build if this file and the
downloads disagree, for example a document listed here that was never
downloaded, or a Chapter 99 list missing from a release while its measure is
in force.

Every date, rate and exemption below was read from the legal texts named in
its entry. Change this file only with the document in hand, and say which
document in the entry.

Scope (owner's decisions, November 2026):
    US: every US tariff that applied to Canadian goods since 2018, global
        measures included when Canada was not exempt. Measures that never took
        effect, and Section 232 actions that only ordered negotiations
        (critical minerals, commercial aircraft, wind turbines, robotics), are
        left out, as are safeguards that excluded Canada (washers, polyester
        staple fibre, quartz surfaces).
    Canada: every United States Surtax Order (Canada's counter-tariffs). The
        February 2025 order (SOR/2025-15) is left out: it was repealed before
        it took effect.
    Rates are the headline rate for Canada. What a good actually paid also
    depends on USMCA/CUSMA treatment, stacking rules and metal-content bases,
    which are noted but not modelled.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# --- What an entry is made of -------------------------------------------------

US = "US"
CANADA = "CA"

# What a product row means.
DUTY = "duty"  # the measure's duty applies to the product
EXEMPT = "exempt"  # the product is exempt from a measure that covers all products
BAN = "ban"  # the product may not be imported

# The kinds of document an entry cites.
FEDERAL_REGISTER = "federal_register"  # by document number, e.g. "2026-14997"
CANADA_GAZETTE = "canada_gazette"  # by registration number, e.g. "SOR/2026-186"
CBP_BULLETIN = "cbp_csms"  # a CBP CSMS bulletin, by number (not in the Federal Register)

# What a document did to a measure.
IMPOSED = "imposed"
AMENDED = "amended"
ENDED = "ended"
GUIDANCE = "guidance"

# A measure's scope.
PRODUCT_LISTS = "product_lists"  # covers the products in its lists
ALL_PRODUCTS = "all_products"  # covers every product, less its exemptions
SCHEDULED = "scheduled"  # announced, not in force yet on the date of the last check

# The acts.
SECTION_232 = "Trade Expansion Act of 1962, section 232 (19 U.S.C. 1862)"
SECTION_201 = "Trade Act of 1974, section 201 (19 U.S.C. 2251)"
SECTION_122 = "Trade Act of 1974, section 122 (19 U.S.C. 2132)"
SECTION_338 = "Tariff Act of 1930, section 338 (19 U.S.C. 1338)"
IEEPA = "International Emergency Economic Powers Act (50 U.S.C. 1701 et seq.)"
CUSTOMS_TARIFF = "Customs Tariff, subsection 53(2) (S.C. 1997, c. 36)"


@dataclass(frozen=True)
class Document:
    """A document behind a measure.

    kind   FEDERAL_REGISTER, CANADA_GAZETTE or CBP_BULLETIN.
    id     Its number in that series.
    role   IMPOSED, AMENDED, ENDED or GUIDANCE.
    label  How it is usually cited, e.g. "Proclamation 11048".
    title, published, url  Only for CBP bulletins, which are not in the
           downloaded Federal Register or Gazette tables.
    """

    kind: str
    id: str
    role: str
    label: str
    title: str = ""
    published: date | None = None
    url: str = ""


@dataclass(frozen=True)
class RatePeriod:
    """The measure's rate for a list's products from start to end (inclusive; None: still)."""

    start: date
    end: date | None
    rate_pct: float | None
    document: str
    note: str = ""


@dataclass(frozen=True)
class Change:
    """A date a Chapter 99 list changed, and the document that changed it.

    A change seen in a tariff schedule release is dated to the latest Change on
    or before that release's start date (and after the release before it); one
    with no such Change keeps the release's date, marked as such.
    """

    day: date
    document: str


@dataclass(frozen=True)
class HtsList:
    """A product list in the US tariff schedule's Chapter 99 (transform/hts_lists.py's list ID)."""

    list_id: str


@dataclass(frozen=True)
class Written:
    """Codes written out here, because the law gives them in words."""

    codes: tuple[str, ...]


@dataclass(frozen=True)
class GazetteSchedule:
    """A schedule of a Canada Gazette order (its first schedule with that number that lists items).

    minus      Schedules whose items are left out (e.g. items another order kept).
    chapters   GOODS: leave out Chapter 98 and 99 items; SPECIAL: only those; ALL: both.
    exclude    Items left out because a later order removed them retroactively.
    """

    registration_number: str
    schedule: str
    minus: tuple[tuple[str, str], ...] = ()
    chapters: str = "goods"
    exclude: tuple[str, ...] = ()


GOODS, SPECIAL, ALL = "goods", "special", "all"


@dataclass(frozen=True)
class CbpList:
    """One of CBP's energy lists (settings.CBP_ENERGY_LISTS), by name."""

    name: str


@dataclass(frozen=True)
class Removal:
    """Codes taken off a list before the list itself ended."""

    day: date  # first day they are no longer covered
    codes: tuple[str, ...]
    document: str


@dataclass(frozen=True)
class ProductList:
    """One list of products a measure covers, with its dates and rates.

    applies_from, applies_to  When the list applied to Canada (inclusive; None: still).
    added_by   The document that put the list's first products on it.
    heading    The Chapter 99 heading or Gazette schedule, for reference.
    """

    list_id: str
    label: str
    source: HtsList | Written | GazetteSchedule | CbpList
    applies_from: date
    applies_to: date | None
    rates: tuple[RatePeriod, ...]
    added_by: str
    heading: str = ""
    treatment: str = DUTY
    changes: tuple[Change, ...] = ()
    removals: tuple[Removal, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class Measure:
    """One tariff measure (US) or counter-tariff order (Canada)."""

    measure_id: str
    country: str  # the country imposing it: US or CA
    act: str
    authority: str  # short name, e.g. "Section 232"
    title: str
    scope: str
    canada_from: date
    canada_to: date | None
    rate_summary: str
    note: str
    documents: tuple[Document, ...]
    lists: tuple[ProductList, ...] = field(default=())


def fr(number: str, role: str, label: str) -> Document:
    return Document(FEDERAL_REGISTER, number, role, label)


def gazette(number: str, role: str, label: str) -> Document:
    return Document(CANADA_GAZETTE, number, role, label)


D = date

# --- Codes written out here ------------------------------------------------------

# Steel articles as Proclamation 9705 and U.S. note 16 define them, as headings
# and subheadings (each covers every line under it). Heading 7216 excludes
# 7216.61.00, 7216.69.00 and 7216.91.00.
STEEL_ARTICLES = (
    "7206",
    "7207",
    "7208",
    "7209",
    "7210",
    "7211",
    "7212",
    "7213",
    "7214",
    "7215",
    "7216",
    "7217",
    "7218",
    "7219",
    "7220",
    "7221",
    "7222",
    "7223",
    "7224",
    "7225",
    "7226",
    "7227",
    "7228",
    "7229",
    "7301.10.00",
    "7302.10",
    "7302.40.00",
    "7302.90",
    "7304",
    "7305",
    "7306",
)
STEEL_NOTE = (
    "Heading 7216 excludes 7216.61.00, 7216.69.00 and 7216.91.00; "
    "headings cover every line under them."
)
ALUMINUM_ARTICLES_2018 = (
    "7601",
    "7604",
    "7605",
    "7606",
    "7607",
    "7608",
    "7609",
    "7616.99.5160",
    "7616.99.5170",
)
ALUMINUM_ARTICLES_2025 = ("7601", "7604", "7605", "7606", "7607", "7608", "7609", "7616.99.51")
SOLAR = ("8541.40.60", "8501.31.80", "8501.61.00", "8507.20.80")

# Section 338 import bans (Proclamations 11061-11063), typed from the annexes,
# which were published only as images. "Packaged": only alcohol in bottles,
# cans, boxes, kegs or similar direct-to-consumption containers.
BAN_ALCOHOL = (
    "2204.21.20",
    "2204.21.30",
    "2204.21.50",
    "2204.21.60",
    "2204.21.80",
    "2204.22.20",
    "2204.22.40",
    "2205.10.30",
    "2208.20.20",
    "2208.20.30",
    "2208.20.40",
    "2208.30.6020",
    "2208.30.6055",
    "2208.30.6065",
    "2208.40.20",
    "2208.40.40",
    "2208.60.10",
    "2208.60.20",
    "2208.70.0030",
    "2208.90.12",
    "2208.90.20",
    "2208.90.25",
    "2208.90.30",
    "2208.90.50",
    "2208.90.72",
)
BAN_ALCOHOL_PACKAGED = (
    "2203.00.00",
    "2204.10.00",
    "2204.22.60",
    "2204.22.80",
    "2204.29.61",
    "2204.29.81",
    "2206.00.15",
    "2206.00.30",
    "2206.00.45",
    "2206.00.60",
    "2206.00.90",
    "2207.10.30",
    "2208.20.10",
    "2208.20.50",
    "2208.20.60",
    "2208.30.30",
    "2208.30.6040",
    "2208.30.6075",
    "2208.40.60",
    "2208.40.80",
    "2208.50.00",
    "2208.60.50",
    "2208.90.10",
    "2208.90.14",
    "2208.90.15",
    "2208.90.35",
    "2208.90.40",
    "2208.90.75",
)
BAN_DAIRY = (
    "0404.10.05",
    "0404.10.08",
    "0404.10.11",
    "0404.10.15",
    "0404.10.20",
    "0404.10.48",
    "0404.10.50",
    "0404.10.90",
    "1702.90.35",
    "1703.10.30",
    "1703.10.50",
    "1703.90.30",
    "1703.90.50",
    "2202.91.00",
)
BAN_MOTOR_VEHICLES = ("8711.50.00",)

# Potash at the 10% IEEPA rate: no official code list exists (U.S. note 2 says
# only "potash that is a product of Canada"); these are the potassium chloride
# and potassium sulphate fertilizers (owner's decision, November 2026).
POTASH = ("3104.20", "3104.30")

# Boats taken off the 2018 Other Goods order by SOR/2019-111.
BOATS_2019 = ("8903.10.00", "8903.91.00", "8903.92.00", "8903.99.90")


def rate(start: date, end: date | None, pct: float | None, document: str, note: str = ""):
    return RatePeriod(start, end, pct, document, note)


METALS_CHANGES = (
    Change(D(2025, 3, 12), "2025-02833"),
    Change(D(2025, 6, 4), "2025-10524"),
    Change(D(2025, 6, 23), "2025-11067"),
    Change(D(2025, 8, 1), "2025-14893"),
    Change(D(2025, 8, 18), "2025-15819"),
    Change(D(2026, 4, 6), "2026-06960"),
    Change(D(2026, 6, 8), "2026-11314"),
)
STEEL_ALUMINUM_2025_RATES = (
    rate(D(2025, 3, 12), D(2025, 6, 3), 25, "2025-02833"),
    rate(D(2025, 6, 4), D(2026, 4, 5), 50, "2025-10524"),
)
S338_CHANGES = (
    Change(D(2026, 8, 22), "2026-17294"),
    Change(D(2026, 9, 15), "2026-18838"),
    Change(D(2026, 10, 30), "2026-22292"),
)
S338_RATES = (rate(D(2026, 8, 22), None, 50, "2026-14991"),)


METALS_2026_START = D(2026, 4, 6)


def metals_2026(
    list_id: str,
    label: str,
    heading: str,
    pct: float,
    note: str = "",
    start: date = METALS_2026_START,
    added_by: str = "2026-06960",
):
    """A list of the 2026 metals regime (U.S. note 16(c)), from 2026-04-06 unless given."""
    return ProductList(
        list_id,
        label,
        HtsList(list_id),
        start,
        None,
        (rate(start, None, pct, added_by, note),),
        added_by,
        heading,
        changes=METALS_CHANGES,
    )


def derivative_2025(list_id: str, label: str, heading: str):
    """A steel or aluminum derivative list of the 2025 regime (to 2026-04-05)."""
    return ProductList(
        list_id,
        label,
        HtsList(list_id),
        D(2025, 3, 12),
        D(2026, 4, 5),
        STEEL_ALUMINUM_2025_RATES,
        "2025-02833",
        heading,
        changes=METALS_CHANGES,
    )


# --- US measures ------------------------------------------------------------------

US_MEASURES: tuple[Measure, ...] = (
    Measure(
        "us_s201_solar_2018",
        US,
        SECTION_201,
        "Section 201 safeguard",
        "Crystalline silicon photovoltaic cells and modules",
        PRODUCT_LISTS,
        D(2018, 2, 7),
        D(2022, 1, 31),
        "30% (year 1), 25% (year 2), 20% (year 3), 18% (year 4); cells: 2.5 GW a year duty-free",
        "Canada included from the start; USTR suspended application to Canada as of 2022-02-01.",
        (
            fr("2018-01592", IMPOSED, "Proclamation 9693"),
            fr("2020-23108", AMENDED, "Proclamation 10101"),
            fr("2022-02906", AMENDED, "Proclamation 10339"),
            fr("2022-15519", ENDED, "USTR notice: suspension for Canada"),
        ),
        (
            ProductList(
                "s201_solar",
                "CSPV cells and modules, and goods with CSPV cells attached",
                Written(SOLAR),
                D(2018, 2, 7),
                D(2022, 1, 31),
                (
                    rate(D(2018, 2, 7), D(2019, 2, 6), 30, "2018-01592"),
                    rate(D(2019, 2, 7), D(2020, 2, 6), 25, "2018-01592"),
                    rate(D(2020, 2, 7), D(2021, 2, 6), 20, "2018-01592"),
                    rate(D(2021, 2, 7), D(2022, 1, 31), 18, "2020-23108"),
                ),
                "2018-01592",
                "9903.45.21-9903.45.25",
                note="Only CSPV goods in these subheadings. Cells: first 2.5 GW a year duty-free.",
            ),
        ),
    ),
    Measure(
        "us_s232_steel_2018",
        US,
        SECTION_232,
        "Section 232",
        "Steel articles",
        PRODUCT_LISTS,
        D(2018, 6, 1),
        D(2019, 5, 19),
        "25%",
        "Global from 2018-03-23; Canada exempt until 2018-06-01, excluded from 2019-05-20.",
        (
            fr("2018-05478", IMPOSED, "Proclamation 9705"),
            fr("2018-06425", AMENDED, "Proclamation 9711"),
            fr("2018-09841", AMENDED, "Proclamation 9740"),
            fr("2018-12140", AMENDED, "Proclamation 9759"),
            fr("2019-11002", ENDED, "Proclamation 9894"),
        ),
        (
            ProductList(
                "s232_steel_2018",
                "Steel articles",
                Written(STEEL_ARTICLES),
                D(2018, 6, 1),
                D(2019, 5, 19),
                (rate(D(2018, 6, 1), D(2019, 5, 19), 25, "2018-05478"),),
                "2018-05478",
                "9903.80.01",
                note=STEEL_NOTE,
            ),
        ),
    ),
    Measure(
        "us_s232_aluminum_2018",
        US,
        SECTION_232,
        "Section 232",
        "Aluminum articles",
        PRODUCT_LISTS,
        D(2018, 6, 1),
        D(2019, 5, 19),
        "10%",
        "Global from 2018-03-23; Canada exempt until 2018-06-01, excluded from 2019-05-20.",
        (
            fr("2018-05477", IMPOSED, "Proclamation 9704"),
            fr("2018-06420", AMENDED, "Proclamation 9710"),
            fr("2018-09840", AMENDED, "Proclamation 9739"),
            fr("2018-12137", AMENDED, "Proclamation 9758"),
            fr("2019-10999", ENDED, "Proclamation 9893"),
        ),
        (
            ProductList(
                "s232_aluminum_2018",
                "Aluminum articles",
                Written(ALUMINUM_ARTICLES_2018),
                D(2018, 6, 1),
                D(2019, 5, 19),
                (rate(D(2018, 6, 1), D(2019, 5, 19), 10, "2018-05477"),),
                "2018-05477",
                "9903.85.01",
            ),
        ),
    ),
    Measure(
        "us_s232_aluminum_2020",
        US,
        SECTION_232,
        "Section 232",
        "Non-alloyed unwrought aluminum from Canada",
        PRODUCT_LISTS,
        D(2020, 8, 16),
        D(2020, 8, 31),
        "10%",
        "Canada only. Removed for entries from 2020-09-01 by Proclamation 10106 (retroactive).",
        (
            fr("2020-17977", IMPOSED, "Proclamation 10060"),
            fr("2020-24200", ENDED, "Proclamation 10106"),
        ),
        (
            ProductList(
                "s232_aluminum_2020",
                "Non-alloyed unwrought aluminum",
                Written(("7601.10",)),
                D(2020, 8, 16),
                D(2020, 8, 31),
                (rate(D(2020, 8, 16), D(2020, 8, 31), 10, "2020-17977"),),
                "2020-17977",
                "9903.85.01",
            ),
        ),
    ),
    Measure(
        "us_ieepa_northern_border_2025",
        US,
        IEEPA,
        "IEEPA",
        "Duties on all products of Canada (northern border)",
        ALL_PRODUCTS,
        D(2025, 3, 4),
        D(2026, 2, 23),
        "25% (to 2025-07-31), 35% (from 2025-08-01); energy and potash 10%",
        "USMCA-qualifying goods exempt from 2025-03-07 (decided shipment by shipment, so not "
        "in the product rows). Section 232 goods not stacked. Collection ended for entries "
        "from 2026-02-24 (CBP CSMS #67834313). The product list for all other goods is not "
        "built yet (owner's decision pending).",
        (
            fr("2025-02406", IMPOSED, "Executive Order 14193"),
            fr("2025-02478", AMENDED, "Executive Order 14197 (pause to 2025-03-04)"),
            fr("2025-03990", AMENDED, "Executive Order 14231 (USMCA exemption, potash 10%)"),
            fr("2025-14999", AMENDED, "Executive Order 14325 (35%)"),
            fr("2026-03832", ENDED, "Executive Order 14389"),
            Document(
                CBP_BULLETIN,
                "64472173",
                GUIDANCE,
                "CBP CSMS #64472173",
                "Energy and Energy Resources from Canada (first list)",
                D(2025, 3, 19),
                "https://content.govdelivery.com/bulletins/gd/USDHSCBP-3d7c46d",
            ),
            Document(
                CBP_BULLETIN,
                "64514918",
                GUIDANCE,
                "CBP CSMS #64514918",
                "Energy and Energy Resources from Canada (second list)",
                D(2025, 3, 24),
                "https://content.govdelivery.com/bulletins/gd/USDHSCBP-3d86b66",
            ),
            Document(
                CBP_BULLETIN,
                "65054354",
                GUIDANCE,
                "CBP CSMS #65054354",
                "Energy and Energy Resources of Canada (replacement list)",
                D(2025, 5, 15),
                "https://content.govdelivery.com/bulletins/gd/USDHSCBP-3e0a692",
            ),
        ),
        (
            ProductList(
                "ieepa_energy_list_1",
                "Energy and energy resources (CBP list of 2025-03-19)",
                CbpList("ieepa_canada_energy_2025_03_19"),
                D(2025, 3, 4),
                D(2025, 3, 23),
                (rate(D(2025, 3, 4), D(2025, 3, 23), 10, "2025-02406"),),
                "64472173",
                "9903.01.13",
                note="CBP's list is non-exhaustive guidance; dated from the start of the duties.",
            ),
            ProductList(
                "ieepa_energy_list_2",
                "Energy and energy resources (CBP list of 2025-03-24)",
                CbpList("ieepa_canada_energy_2025_03_24"),
                D(2025, 3, 24),
                D(2025, 5, 14),
                (rate(D(2025, 3, 24), D(2025, 5, 14), 10, "2025-02406"),),
                "64514918",
                "9903.01.13",
                note="CBP's list is guidance and non-exhaustive.",
            ),
            ProductList(
                "ieepa_energy_list_3",
                "Energy and energy resources (CBP list of 2025-05-15)",
                CbpList("ieepa_canada_energy_2025_05_15"),
                D(2025, 5, 15),
                D(2026, 2, 23),
                (rate(D(2025, 5, 15), D(2026, 2, 23), 10, "2025-02406"),),
                "65054354",
                "9903.01.13",
                note="CBP's list is guidance and non-exhaustive.",
            ),
            ProductList(
                "ieepa_potash",
                "Potash",
                Written(POTASH),
                D(2025, 3, 4),
                D(2026, 2, 23),
                (
                    rate(D(2025, 3, 4), D(2025, 3, 6), 25, "2025-02406"),
                    rate(D(2025, 3, 7), D(2026, 2, 23), 10, "2025-03990"),
                ),
                "2025-02406",
                "9903.01.15",
                note="No official code list; potassium chloride and sulphate (owner's decision).",
            ),
        ),
    ),
    Measure(
        "us_s232_steel_aluminum_2025",
        US,
        SECTION_232,
        "Section 232",
        "Steel, aluminum and their derivatives (2025 regime)",
        PRODUCT_LISTS,
        D(2025, 3, 12),
        D(2026, 4, 5),
        "25%, then 50% from 2025-06-04",
        "Canada's exemption ended 2025-03-12. Derivative duties apply to the metal content. "
        "Replaced by the 2026 metals regime on 2026-04-06.",
        (
            fr("2025-02832", IMPOSED, "Proclamation 10895"),
            fr("2025-02833", IMPOSED, "Proclamation 10896"),
            fr("2025-10524", AMENDED, "Proclamation 10947 (50%)"),
            fr("2025-11067", AMENDED, "BIS notice: appliances added to steel derivatives"),
            fr("2025-15819", AMENDED, "BIS notice: derivative inclusions"),
            fr("2026-06960", ENDED, "Proclamation 11021 (2026 regime)"),
        ),
        (
            ProductList(
                "s232_steel_articles_2025",
                "Steel articles (U.S. note 16(j))",
                Written(STEEL_ARTICLES),
                D(2025, 3, 12),
                D(2026, 4, 5),
                STEEL_ALUMINUM_2025_RATES,
                "2025-02833",
                "9903.81.87",
                note=STEEL_NOTE,
            ),
            ProductList(
                "s232_aluminum_articles_2025",
                "Aluminum articles (U.S. note 19(g))",
                Written(ALUMINUM_ARTICLES_2025),
                D(2025, 3, 12),
                D(2026, 4, 5),
                STEEL_ALUMINUM_2025_RATES,
                "2025-02832",
                "9903.85.02",
            ),
            derivative_2025(
                "s232_steel_deriv_l",
                "Derivative steel: nails, stampings (note 16(l))",
                "9903.81.89",
            ),
            derivative_2025(
                "s232_steel_deriv_m", "Derivative steel, chapter 73 (note 16(m))", "9903.81.90"
            ),
            derivative_2025(
                "s232_steel_deriv_n", "Derivative steel, other chapters (note 16(n))", "9903.81.91"
            ),
            derivative_2025("s232_alum_deriv_i", "Derivative aluminum (note 19(i))", "9903.85.04"),
            derivative_2025(
                "s232_alum_deriv_j", "Derivative aluminum, chapter 76 (note 19(j))", "9903.85.07"
            ),
            derivative_2025(
                "s232_alum_deriv_k",
                "Derivative aluminum, other chapters (note 19(k))",
                "9903.85.08",
            ),
        ),
    ),
    Measure(
        "us_s232_copper_2025",
        US,
        SECTION_232,
        "Section 232",
        "Semi-finished copper and copper-intensive derivatives",
        PRODUCT_LISTS,
        D(2025, 8, 1),
        D(2026, 4, 5),
        "50% (on copper content)",
        "Folded into the 2026 metals regime on 2026-04-06.",
        (
            fr("2025-14893", IMPOSED, "Proclamation 10962"),
            fr("2026-06960", ENDED, "Proclamation 11021"),
        ),
        (
            ProductList(
                "s232_copper_2025",
                "Semi-finished copper and derivatives (note 36(b))",
                HtsList("s232_copper_2025"),
                D(2025, 8, 1),
                D(2026, 4, 5),
                (rate(D(2025, 8, 1), D(2026, 4, 5), 50, "2025-14893", "on copper content"),),
                "2025-14893",
                "9903.78.01",
                changes=METALS_CHANGES,
            ),
        ),
    ),
    Measure(
        "us_s232_metals_2026",
        US,
        SECTION_232,
        "Section 232",
        "Aluminum, steel, copper and derivatives (2026 regime)",
        PRODUCT_LISTS,
        D(2026, 4, 6),
        None,
        "Lists (i)-(v) 50%; (vi)-(viii) and (xi) 25%; (ix)-(x) 15% total",
        "Limited Canadian and Mexican auto-supply quantities may get reduced rates "
        "(9903.82.18/19); USMCA derivative steel content rules (9903.82.20/21).",
        (
            fr("2026-06960", IMPOSED, "Proclamation 11021"),
            fr("2026-11314", AMENDED, "Proclamation 11032"),
        ),
        (
            metals_2026("m26_i_aluminum", "(i) Articles of aluminum", "9903.82.02", 50),
            metals_2026(
                "m26_ii_derivative_aluminum", "(ii) Derivative aluminum articles", "9903.82.02", 50
            ),
            metals_2026("m26_iii_steel", "(iii) Articles of steel", "9903.82.02", 50),
            metals_2026(
                "m26_iv_derivative_steel", "(iv) Derivative steel articles", "9903.82.02", 50
            ),
            metals_2026("m26_v_copper", "(v) Articles of copper", "9903.82.02", 50),
            metals_2026(
                "m26_vi_derivative_aluminum", "(vi) Derivative aluminum articles", "9903.82.09", 25
            ),
            metals_2026(
                "m26_vii_derivative_steel", "(vii) Derivative steel articles", "9903.82.09", 25
            ),
            metals_2026("m26_viii_copper", "(viii) Articles of copper", "9903.82.09", 25),
            metals_2026(
                "m26_ix_derivative_aluminum",
                "(ix) Derivative aluminum (equipment)",
                "9903.82.10",
                15,
                "total duty including the MFN rate is 15%",
            ),
            metals_2026(
                "m26_x_derivative_steel",
                "(x) Derivative steel (equipment)",
                "9903.82.10",
                15,
                "total duty including the MFN rate is 15%",
            ),
            metals_2026(
                "m26_xi_derivative_steel",
                "(xi) Derivative steel (mobile equipment)",
                "9903.82.09",
                25,
                start=D(2026, 6, 8),
                added_by="2026-11314",
            ),
        ),
    ),
    Measure(
        "us_s232_autos_2025",
        US,
        SECTION_232,
        "Section 232",
        "Passenger vehicles, light trucks and parts",
        PRODUCT_LISTS,
        D(2025, 4, 3),
        None,
        "25% (vehicles from 2025-04-03; listed parts from 2025-05-03)",
        "USMCA vehicles: 25% on non-US content only; USMCA-compliant parts exempt. Parts certified "
        "for US auto production (9903.94.07) have no list and are not in the product rows.",
        (
            fr("2025-05930", IMPOSED, "Proclamation 10908"),
            fr("2025-07833", AMENDED, "Proclamation 10925"),
        ),
        (
            ProductList(
                "s232_autos_vehicles",
                "Passenger vehicles and light trucks (note 33(b))",
                HtsList("s232_autos_vehicles"),
                D(2025, 4, 3),
                None,
                (rate(D(2025, 4, 3), None, 25, "2025-05930", "USMCA vehicles: on non-US content"),),
                "2025-05930",
                "9903.94.01",
                changes=(Change(D(2025, 4, 3), "2025-05930"),),
            ),
            ProductList(
                "s232_autos_parts",
                "Automobile parts (note 33(g))",
                HtsList("s232_autos_parts"),
                D(2025, 5, 3),
                None,
                (rate(D(2025, 5, 3), None, 25, "2025-05930", "USMCA-compliant parts exempt"),),
                "2025-05930",
                "9903.94.05",
                changes=(Change(D(2025, 5, 3), "2025-05930"),),
            ),
        ),
    ),
    Measure(
        "us_s232_lumber_2025",
        US,
        SECTION_232,
        "Section 232",
        "Softwood lumber, upholstered furniture, kitchen cabinets and vanities",
        PRODUCT_LISTS,
        D(2025, 10, 14),
        None,
        "Softwood lumber 10%; upholstered furniture 25%; cabinets 25%",
        "Planned increases deferred by Proclamation 11000. Canadian softwood lumber also pays "
        "antidumping and countervailing duties (not included).",
        (
            fr("2025-19482", IMPOSED, "Proclamation 10976"),
            fr("2026-00327", AMENDED, "Proclamation 11000"),
        ),
        tuple(
            ProductList(
                list_id,
                label,
                HtsList(list_id),
                D(2025, 10, 14),
                None,
                (rate(D(2025, 10, 14), None, pct, "2025-19482"),),
                "2025-19482",
                heading,
                changes=(
                    Change(D(2025, 10, 14), "2025-19482"),
                    Change(D(2026, 1, 1), "2026-00327"),
                ),
            )
            for list_id, label, heading, pct in (
                (
                    "s232_lumber_softwood",
                    "Softwood timber and lumber (note 37(b))",
                    "9903.76.01",
                    10,
                ),
                (
                    "s232_lumber_upholstered",
                    "Upholstered wooden furniture (note 37(d))",
                    "9903.76.02",
                    25,
                ),
                (
                    "s232_lumber_cabinets",
                    "Kitchen cabinets and vanities (note 37(f))",
                    "9903.76.03",
                    25,
                ),
            )
        ),
    ),
    Measure(
        "us_s232_mhdv_2025",
        US,
        SECTION_232,
        "Section 232",
        "Medium- and heavy-duty vehicles, parts and buses",
        PRODUCT_LISTS,
        D(2025, 11, 1),
        None,
        "Vehicles 25%; parts 25%; buses 10%",
        "USMCA-qualifying vehicles: 25% on non-US content (9903.74.03).",
        (fr("2025-19639", IMPOSED, "Proclamation 10984"),),
        tuple(
            ProductList(
                list_id,
                label,
                HtsList(list_id),
                D(2025, 11, 1),
                None,
                (rate(D(2025, 11, 1), None, pct, "2025-19639"),),
                "2025-19639",
                heading,
                changes=(Change(D(2025, 11, 1), "2025-19639"),),
            )
            for list_id, label, heading, pct in (
                (
                    "s232_mhdv_vehicles",
                    "Medium- and heavy-duty vehicles (note 38(b))",
                    "9903.74.01",
                    25,
                ),
                ("s232_mhdv_buses", "Buses (note 38(c))", "9903.74.02", 10),
                (
                    "s232_mhdv_parts",
                    "Medium- and heavy-duty vehicle parts (note 38(i))",
                    "9903.74.08",
                    25,
                ),
            )
        ),
    ),
    Measure(
        "us_s232_semiconductors_2026",
        US,
        SECTION_232,
        "Section 232",
        "Semiconductor articles (narrow technical scope)",
        PRODUCT_LISTS,
        D(2026, 1, 15),
        None,
        "25%",
        "Only products meeting technical parameters; broad end-use exemptions (9903.79.02-09).",
        (fr("2026-01052", IMPOSED, "Proclamation 11002"),),
        (
            ProductList(
                "s232_semiconductors",
                "Semiconductor articles (note 39(b))",
                HtsList("s232_semiconductors"),
                D(2026, 1, 15),
                None,
                (rate(D(2026, 1, 15), None, 25, "2026-01052"),),
                "2026-01052",
                "9903.79.01",
                changes=(Change(D(2026, 1, 15), "2026-01052"),),
            ),
        ),
    ),
    Measure(
        "us_s122_surcharge_2026",
        US,
        SECTION_122,
        "Section 122",
        "Temporary import surcharge (balance of payments)",
        ALL_PRODUCTS,
        D(2026, 2, 24),
        D(2026, 7, 23),
        "10%",
        "Canadian goods entered duty-free under USMCA exempt (9903.03.07); Section 232 goods "
        "exempt. The exemption lists are in the product rows; expired after 150 days.",
        (fr("2026-03824", IMPOSED, "Proclamation 11012"),),
        (
            ProductList(
                "s122_exempt_annex_ii",
                "Exempt subheadings (Annex II; note 2(aa)(ii))",
                HtsList("s122_exempt_annex_ii"),
                D(2026, 2, 24),
                D(2026, 7, 23),
                (rate(D(2026, 2, 24), D(2026, 7, 23), None, "2026-03824"),),
                "2026-03824",
                "9903.03.03",
                EXEMPT,
                changes=(Change(D(2026, 2, 24), "2026-03824"),),
            ),
            ProductList(
                "s122_exempt_particular",
                "Exempt particular articles (note 2(aa)(iii))",
                HtsList("s122_exempt_particular"),
                D(2026, 2, 24),
                D(2026, 7, 23),
                (rate(D(2026, 2, 24), D(2026, 7, 23), None, "2026-03824"),),
                "2026-03824",
                "9903.03.04",
                EXEMPT,
                changes=(Change(D(2026, 2, 24), "2026-03824"),),
            ),
        ),
    ),
    Measure(
        "us_s232_pharma_2026",
        US,
        SECTION_232,
        "Section 232",
        "Patented pharmaceuticals and ingredients",
        PRODUCT_LISTS,
        D(2026, 7, 31),
        None,
        "100% (20% with an approved onshoring plan); generics excluded",
        "From 2026-07-31 for companies in Annex III, 2026-09-29 for others.",
        (fr("2026-06956", IMPOSED, "Proclamation 11020"),),
        (
            ProductList(
                "s232_pharma",
                "Patented pharmaceuticals and ingredients (note 40(c))",
                HtsList("s232_pharma"),
                D(2026, 7, 31),
                None,
                (
                    rate(
                        D(2026, 7, 31),
                        None,
                        100,
                        "2026-06956",
                        "2026-09-29 for companies not in Annex III",
                    ),
                ),
                "2026-06956",
                "9903.04.60",
                changes=(
                    Change(D(2026, 7, 31), "2026-06956"),
                    Change(D(2026, 9, 29), "2026-06956"),
                ),
            ),
        ),
    ),
    Measure(
        "us_s338_canada_2026",
        US,
        SECTION_338,
        "Section 338",
        "Duties to offset Canadian discrimination (alcohol, dairy, motor vehicles)",
        PRODUCT_LISTS,
        D(2026, 8, 22),
        None,
        "50%; import bans on some products from 2026-09-29",
        "Canada only. The effective date moved from 2026-08-19 to 2026-08-22 (Proclamation 11056). "
        "From 2026-09-15 the dairy list alone keeps the exemption for Section 232 goods.",
        (
            fr("2026-14991", IMPOSED, "Proclamation 11046 (alcohol)"),
            fr("2026-14992", IMPOSED, "Proclamation 11047 (dairy)"),
            fr("2026-14997", IMPOSED, "Proclamation 11048 (motor vehicles)"),
            fr("2026-17294", AMENDED, "Proclamation 11056 (start moved to 2026-08-22)"),
            fr("2026-18835", AMENDED, "Proclamation 11061 (alcohol import ban)"),
            fr("2026-18836", AMENDED, "Proclamation 11062 (dairy import ban)"),
            fr("2026-18837", AMENDED, "Proclamation 11063 (motor vehicle import ban)"),
            fr("2026-18838", AMENDED, "Proclamation 11064 (alcohol list)"),
            fr("2026-18839", AMENDED, "Proclamation 11065 (motor vehicle list)"),
            fr("2026-22292", AMENDED, "Proclamation 11076 (motor vehicle list)"),
        ),
        (
            ProductList(
                "s338_alcohol",
                "Alcohol case (note 51(b)(1))",
                HtsList("s338_alcohol"),
                D(2026, 8, 22),
                None,
                S338_RATES,
                "2026-14991",
                "9903.03.12",
                changes=S338_CHANGES,
            ),
            ProductList(
                "s338_dairy",
                "Dairy case (note 51(b)(2))",
                HtsList("s338_dairy"),
                D(2026, 8, 22),
                None,
                S338_RATES,
                "2026-14992",
                "9903.03.13",
                changes=S338_CHANGES,
            ),
            ProductList(
                "s338_motor_vehicles",
                "Motor vehicle case (note 51(b)(3))",
                HtsList("s338_motor_vehicles"),
                D(2026, 8, 22),
                None,
                S338_RATES,
                "2026-14997",
                "9903.03.14",
                changes=S338_CHANGES,
            ),
            ProductList(
                "s338_civil_aircraft_exempt",
                "Civil aircraft and parts (note 51(d))",
                HtsList("s338_civil_aircraft_exempt"),
                D(2026, 8, 22),
                None,
                (rate(D(2026, 8, 22), None, None, "2026-14991"),),
                "2026-14991",
                "9903.03.16",
                EXEMPT,
                changes=S338_CHANGES,
                note="Exempt only when the goods meet General Note 6 (civil aircraft).",
            ),
            ProductList(
                "s338_ban_alcohol",
                "Alcohol import ban (Proclamation 11061)",
                Written(BAN_ALCOHOL),
                D(2026, 9, 29),
                None,
                (rate(D(2026, 9, 29), None, None, "2026-18835"),),
                "2026-18835",
                treatment=BAN,
            ),
            ProductList(
                "s338_ban_alcohol_packaged",
                "Alcohol import ban, packaged only (Proclamation 11061)",
                Written(BAN_ALCOHOL_PACKAGED),
                D(2026, 9, 29),
                None,
                (rate(D(2026, 9, 29), None, None, "2026-18835"),),
                "2026-18835",
                treatment=BAN,
                note="Only alcohol in bottles, cans, boxes, kegs or similar containers.",
            ),
            ProductList(
                "s338_ban_dairy",
                "Dairy import ban (Proclamation 11062)",
                Written(BAN_DAIRY),
                D(2026, 9, 29),
                None,
                (rate(D(2026, 9, 29), None, None, "2026-18836"),),
                "2026-18836",
                treatment=BAN,
            ),
            ProductList(
                "s338_ban_motor_vehicles",
                "Motor vehicle import ban (Proclamation 11063)",
                Written(BAN_MOTOR_VEHICLES),
                D(2026, 9, 29),
                None,
                (rate(D(2026, 9, 29), None, None, "2026-18837"),),
                "2026-18837",
                treatment=BAN,
            ),
        ),
    ),
    Measure(
        "us_s232_uas_2026",
        US,
        SECTION_232,
        "Section 232",
        "Unmanned aircraft systems and components",
        PRODUCT_LISTS,
        D(2026, 9, 3),
        None,
        "100% (UAS, docking stations, large-UAS parts, thermal-imaging UAS); 25% other UAS",
        "Listed components 25% from 2027-02-09 (not yet in the tariff schedule).",
        (fr("2026-16979", IMPOSED, "Proclamation 11055"),),
        tuple(
            ProductList(
                list_id,
                label,
                HtsList(list_id),
                D(2026, 9, 3),
                None,
                (rate(D(2026, 9, 3), None, pct, "2026-16979"),),
                "2026-16979",
                heading,
                changes=(Change(D(2026, 9, 3), "2026-16979"),),
            )
            for list_id, label, heading, pct in (
                (
                    "uas_1_aircraft_docking",
                    "(1) UAS, docking stations and parts",
                    "9903.08.21",
                    100,
                ),
                ("uas_2_parts_over_25kg", "(2) Parts for UAS over 25 kg", "9903.08.21", 100),
                ("uas_3_thermal", "(3) UAS with thermal imaging", "9903.08.21", 100),
                ("uas_4_non_thermal", "(4) UAS without thermal imaging", "9903.08.22", 25),
            )
        ),
    ),
    Measure(
        "us_s232_polysilicon_2026",
        US,
        SECTION_232,
        "Section 232",
        "Polysilicon and derivatives",
        SCHEDULED,
        D(2026, 12, 4),
        None,
        "15% from 2026-12-04",
        "Not in force at the last check; annex image-only, not yet in the tariff schedule.",
        (fr("2026-16400", IMPOSED, "Proclamation 11052"),),
    ),
)


# --- Canadian counter-tariffs -----------------------------------------------------


def ca_list(list_id, label, source, start, end, pct, document, note="", removals=()):
    """A Canadian surtax schedule at one rate for its whole period."""
    return ProductList(
        list_id,
        label,
        source,
        start,
        end,
        (rate(start, end, pct, document),),
        document,
        heading=f"{source.registration_number} schedule {source.schedule or '(only)'}",
        removals=removals,
        note=note,
    )


CH_98_99_NOTE = (
    "Chapter 98/99 item: surtaxed at the rate of the good it would otherwise be classified as."
)

CA_MEASURES: tuple[Measure, ...] = (
    Measure(
        "ca_2018_steel_aluminum",
        CANADA,
        CUSTOMS_TARIFF,
        "Customs Tariff s.53(2)",
        "United States Surtax Order (Steel and Aluminum)",
        PRODUCT_LISTS,
        D(2018, 7, 1),
        D(2019, 5, 18),
        "10% (aluminum), 25% (steel)",
        "Responded to the US Section 232 steel and aluminum tariffs (2018).",
        (
            gazette("SOR/2018-152", IMPOSED, "SOR/2018-152"),
            gazette("SOR/2019-143", ENDED, "SOR/2019-143"),
        ),
        (
            ca_list(
                "ca_2018_aluminum",
                "Aluminum (Schedule 1)",
                GazetteSchedule("SOR/2018-152", "1"),
                D(2018, 7, 1),
                D(2019, 5, 18),
                10,
                "SOR/2018-152",
            ),
            ca_list(
                "ca_2018_steel",
                "Steel (Schedule 2)",
                GazetteSchedule("SOR/2018-152", "2"),
                D(2018, 7, 1),
                D(2019, 5, 18),
                25,
                "SOR/2018-152",
            ),
        ),
    ),
    Measure(
        "ca_2018_other_goods",
        CANADA,
        CUSTOMS_TARIFF,
        "Customs Tariff s.53(2)",
        "United States Surtax Order (Other Goods)",
        PRODUCT_LISTS,
        D(2018, 7, 1),
        D(2019, 5, 18),
        "10%",
        "Responded to the US Section 232 steel and aluminum tariffs (2018). Boats out 2019-04-30.",
        (
            gazette("SOR/2018-153", IMPOSED, "SOR/2018-153"),
            gazette("SOR/2019-111", AMENDED, "SOR/2019-111"),
            gazette("SOR/2019-144", ENDED, "SOR/2019-144"),
        ),
        (
            ca_list(
                "ca_2018_other_goods",
                "Other goods (the schedule)",
                GazetteSchedule("SOR/2018-153", ""),
                D(2018, 7, 1),
                D(2019, 5, 18),
                10,
                "SOR/2018-153",
                removals=(Removal(D(2019, 4, 30), BOATS_2019, "SOR/2019-111"),),
            ),
        ),
    ),
    Measure(
        "ca_2025_1",
        CANADA,
        CUSTOMS_TARIFF,
        "Customs Tariff s.53(2)",
        "United States Surtax Order (2025-1)",
        PRODUCT_LISTS,
        D(2025, 3, 4),
        D(2025, 8, 31),
        "25%",
        "Responded to the US IEEPA duties (2025). Repealed from 2025-09-01.",
        (
            gazette("SOR/2025-66", IMPOSED, "SOR/2025-66"),
            gazette("SOR/2025-119", AMENDED, "SOR/2025-119"),
            gazette("SOR/2025-181", ENDED, "SOR/2025-181"),
        ),
        (
            ca_list(
                "ca_2025_1_goods",
                "Goods (the schedule)",
                GazetteSchedule("SOR/2025-66", ""),
                D(2025, 3, 4),
                D(2025, 8, 31),
                25,
                "SOR/2025-66",
            ),
            ca_list(
                "ca_2025_1_special",
                "Chapter 98/99 items (SOR/2025-181 Schedule 2, retroactive)",
                GazetteSchedule("SOR/2025-181", "2", chapters=SPECIAL),
                D(2025, 3, 4),
                D(2025, 8, 31),
                None,
                "SOR/2025-181",
                CH_98_99_NOTE,
            ),
        ),
    ),
    Measure(
        "ca_2025_steel_aluminum",
        CANADA,
        CUSTOMS_TARIFF,
        "Customs Tariff s.53(2)",
        "United States Surtax Order (Steel and Aluminum 2025)",
        PRODUCT_LISTS,
        D(2025, 3, 13),
        None,
        "25%; most items 50% from 2026-09-08",
        "Responded to the US Section 232 steel and aluminum tariffs (2025). Non-steel and "
        "non-aluminum goods removed from 2025-09-01 (SOR/2025-181).",
        (
            gazette("SOR/2025-95", IMPOSED, "SOR/2025-95"),
            gazette("SOR/2025-119", AMENDED, "SOR/2025-119"),
            gazette("SOR/2025-181", AMENDED, "SOR/2025-181"),
            gazette("SOR/2026-187", AMENDED, "SOR/2026-187"),
        ),
        (
            ca_list(
                "ca_2025_sa_other_goods",
                "Other goods (Schedule 1 items dropped by SOR/2025-181)",
                GazetteSchedule("SOR/2025-95", "1", minus=(("SOR/2025-181", "1"),)),
                D(2025, 3, 13),
                D(2025, 8, 31),
                25,
                "SOR/2025-95",
            ),
            ca_list(
                "ca_2025_sa_aluminum",
                "Aluminum (Schedule 1 as replaced by SOR/2025-181)",
                GazetteSchedule("SOR/2025-181", "1"),
                D(2025, 3, 13),
                D(2026, 9, 7),
                25,
                "SOR/2025-95",
            ),
            ca_list(
                "ca_2025_sa_steel",
                "Steel (Schedule 2)",
                GazetteSchedule("SOR/2025-95", "2"),
                D(2025, 3, 13),
                D(2026, 9, 7),
                25,
                "SOR/2025-95",
            ),
            ca_list(
                "ca_2025_sa_aluminum_25",
                "Aluminum at 25% (Schedule 1, SOR/2026-187)",
                GazetteSchedule("SOR/2026-187", "1"),
                D(2026, 9, 8),
                None,
                25,
                "SOR/2026-187",
            ),
            ca_list(
                "ca_2025_sa_aluminum_50",
                "Aluminum at 50% (Schedule 1.1, SOR/2026-187)",
                GazetteSchedule("SOR/2026-187", "1.1"),
                D(2026, 9, 8),
                None,
                50,
                "SOR/2026-187",
            ),
            ca_list(
                "ca_2025_sa_steel_25",
                "Steel at 25% (Schedule 2, SOR/2026-187)",
                GazetteSchedule("SOR/2026-187", "2"),
                D(2026, 9, 8),
                None,
                25,
                "SOR/2026-187",
            ),
            ca_list(
                "ca_2025_sa_steel_50",
                "Steel at 50% (Schedule 2.1, SOR/2026-187)",
                GazetteSchedule("SOR/2026-187", "2.1"),
                D(2026, 9, 8),
                None,
                50,
                "SOR/2026-187",
            ),
            ca_list(
                "ca_2025_sa_special_aluminum",
                "Chapter 98/99 items for aluminum (Schedule 3)",
                GazetteSchedule("SOR/2025-95", "3", chapters=SPECIAL, exclude=("9966.00.00",)),
                D(2025, 3, 13),
                None,
                None,
                "SOR/2025-95",
                CH_98_99_NOTE,
            ),
            ca_list(
                "ca_2025_sa_special_steel",
                "Chapter 98/99 items for steel (Schedule 4, SOR/2025-181)",
                GazetteSchedule("SOR/2025-181", "4", chapters=SPECIAL),
                D(2025, 3, 13),
                None,
                None,
                "SOR/2025-181",
                CH_98_99_NOTE,
            ),
        ),
    ),
    Measure(
        "ca_2025_motor_vehicles",
        CANADA,
        CUSTOMS_TARIFF,
        "Customs Tariff s.53(2)",
        "United States Surtax Order (Motor Vehicles 2025)",
        PRODUCT_LISTS,
        D(2025, 4, 9),
        None,
        "25%; CUSMA vehicles taxed on non-Canadian/Mexican content (deduction of at least 15%)",
        "Responded to the US Section 232 auto tariffs (2025).",
        (
            gazette("SOR/2025-118", IMPOSED, "SOR/2025-118"),
            gazette("SOR/2025-181", AMENDED, "SOR/2025-181"),
        ),
        (
            ca_list(
                "ca_2025_motor_vehicles",
                "Motor vehicles (Schedule 1)",
                GazetteSchedule("SOR/2025-118", "1"),
                D(2025, 4, 9),
                None,
                25,
                "SOR/2025-118",
                "CUSMA vehicles: 25% on value less Canadian/Mexican content (at least 15%).",
            ),
            ca_list(
                "ca_2025_mv_special",
                "Chapter 98/99 items (Schedule 2)",
                GazetteSchedule("SOR/2025-118", "2", chapters=SPECIAL, exclude=("9966.00.00",)),
                D(2025, 4, 9),
                None,
                None,
                "SOR/2025-118",
                CH_98_99_NOTE,
            ),
        ),
    ),
    Measure(
        "ca_2026",
        CANADA,
        CUSTOMS_TARIFF,
        "Customs Tariff s.53(2)",
        "United States Surtax Order (2026)",
        PRODUCT_LISTS,
        D(2026, 9, 8),
        None,
        "15%, 25% or 50% by schedule",
        "Responded to the US Section 338 duties (2026).",
        (gazette("SOR/2026-186", IMPOSED, "SOR/2026-186"),),
        (
            ca_list(
                "ca_2026_15",
                "Goods at 15% (Schedule 1)",
                GazetteSchedule("SOR/2026-186", "1"),
                D(2026, 9, 8),
                None,
                15,
                "SOR/2026-186",
            ),
            ca_list(
                "ca_2026_25",
                "Goods at 25% (Schedule 2)",
                GazetteSchedule("SOR/2026-186", "2"),
                D(2026, 9, 8),
                None,
                25,
                "SOR/2026-186",
            ),
            ca_list(
                "ca_2026_50",
                "Goods at 50% (Schedule 3)",
                GazetteSchedule("SOR/2026-186", "3"),
                D(2026, 9, 8),
                None,
                50,
                "SOR/2026-186",
            ),
            ca_list(
                "ca_2026_special",
                "Chapter 98/99 items (Schedule 4)",
                GazetteSchedule("SOR/2026-186", "4", chapters=SPECIAL),
                D(2026, 9, 8),
                None,
                None,
                "SOR/2026-186",
                CH_98_99_NOTE,
            ),
        ),
    ),
)

MEASURES: tuple[Measure, ...] = US_MEASURES + CA_MEASURES
