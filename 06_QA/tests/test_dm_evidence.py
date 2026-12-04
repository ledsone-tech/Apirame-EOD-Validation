"""Shopify evidence in a DM EOD: normalising, associating, resolving.

Before 2026-11-26 every EOD activity on the dashboard read
`UNMATCHED_EOD_ACTIVITY`, `NOT CHECKED`, with an empty identifier - while
thirty-one usable product and collection URLs sat parsed in memory one
field away. `ActivityFacts` simply had nowhere to put them, and
`evidence_check` was a literal that nothing ever computed.

The thirty-one URLs below are the real ones from the two pilot dates.
Every one of them resolved against the live warehouse on 2026-11-26, so
a failure here means the parsing or the resolution contract moved, not
that the data is unknown.

No database is used: `FakeWarehouse` answers the two queries from a
fixture built out of what the live reads returned.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import dm_evidence as ev                # noqa: E402
from collector import dm_task_report as dtr            # noqa: E402

UTM = "?utm_source=chatgpt.com"
UK = "https://ledsone.co.uk"
US = "https://ledsone.us"

#: exactly what she submitted on 2026-11-24 - 3 collections, 12 products
URLS_24 = [
    UK + "/collections/bathroom-lighting",
    UK + "/collections/pipe-light-accessories",
    UK + "/products/3-pack-vintage-lamp-retro-wall-light-white-lamp-fixtures",
    UK + "/products/vintage-industrial-style-indoor-single-wall-lights-"
         "scone-down-lights-porch-lamps",
    UK + "/products/wall-lamp-retro-wheel-light-rustic-vintage-pipe-"
         "industrial-steampunk-lighting",
    UK + "/products/vintage-retro-light-shade-ceiling-industrial-e27-"
         "wall-lights-sconce-lamp-fixture",
    UK + "/products/mounting-clip-for-8-x-16mm-led-neon-flex-accessories",
    UK + "/products/mounting-clip-for-17mm-round-led-neon-flex-accessories",
    UK + "/products/ceiling-hook-plate-fixing-bracket-for-chandelier-"
         "lights-heavy-duty-steel-type-2-hook",
    UK + "/products/rose-gold-color-dimmer-switch-4m-fabric-flex-cable-"
         "plug-in-pendant-lamp-e27-holder",
    UK + "/products/gold-color-dimmer-switch-4m-fabric-flex-cable-plug-"
         "in-pendant-lamp-e27-holder",
    US + "/collections/dining-room-lighting",
    US + "/products/3-way-pendant-light-industrial",
    US + "/products/3-light-multi-cluster",
    US + "/products/natural-jute-3-light-pendant-light-1223",
]

#: and on 2026-11-25 - 3 collections, 13 products
URLS_25 = [
    UK + "/collections/wire-cage-pendant-light",
    UK + "/products/swan-neck-wall-light-indoor-lamp",
    UK + "/products/copper-industrial-vintage-retro-metallic-sconce-"
         "wall-light-lamp-fitting",
    UK + "/products/indoor-retro-sconce-wall-light-fitting-fixture",
    UK + "/products/umbrella-wall-sconce",
    UK + "/products/short-arm-half-thin-holder-wall-light",
    UK + "/products/wall-lights-vintage-modern-industrial-rustic-"
         "steampunk-metal-waterpipe-uk",
    UK + "/products/modern-pendant-light-metal-ceiling-lamp-shade",
    UK + "/products/pendant-light-suspended-ceiling-light",
    UK + "/products/retro-hemp-rope-iron-pendant-hanging-set",
    UK + "/products/pendant-light-fitting-ceiling-rose-e27-holder-"
         "hanging-lighting",
    UK + "/collections/led-transformers",
    US + "/products/industrial-swing-arm-wall-sconce-light",
    US + "/products/vintage-industrial-ceiling-rose-flex-kit-antique-"
         "brass-e26",
    US + "/products/minimalist-industrial-swag-ceiling-pendant-kit",
    US + "/collections/wall-light",
]

ALL_URLS = URLS_24 + URLS_25


class Ev:
    """Stands in for `dm_dashboard_eod.Evidence`."""

    def __init__(self, url):
        self.url = url


class Act:
    """Stands in for one parsed EOD activity."""

    def __init__(self, index, description):
        self.index = index
        self.description = description


# --------------------------------------------------------------------------
# normalising all thirty-one
# --------------------------------------------------------------------------

@pytest.mark.parametrize("url", ALL_URLS)
def test_every_pilot_url_normalises(url):
    ref = ev.normalise(url + UTM)
    assert ref is not None, url
    assert ref.host in ("ledsone.co.uk", "ledsone.us")
    assert ref.kind in ("products", "collections")
    assert ref.handle and " " not in ref.handle


def test_all_thirty_one_and_no_duplicates():
    refs = [ev.normalise(u) for u in ALL_URLS]
    assert len(refs) == 31
    assert len({(r.host, r.kind, r.handle) for r in refs}) == 31


@pytest.mark.parametrize("url", ALL_URLS)
def test_the_original_url_survives_normalisation(url):
    """What she wrote is what a reader pastes into a browser to check the
    work, so the tracking query is dropped from the KEY, not from the
    record."""
    ref = ev.normalise(url + UTM)
    assert ref.source_url == url + UTM
    assert ref.base == url
    assert UTM not in ref.base


def test_a_non_shopify_url_is_not_guessed_at():
    for u in ("https://ledsone.co.uk", "https://ledsone.co.uk/blogs/news/x",
              "https://docs.google.com/spreadsheets/d/abc", "", None):
        assert ev.normalise(u) is None


def test_the_counts_match_the_two_reports():
    for urls, collections, products in ((URLS_24, 3, 12), (URLS_25, 3, 13)):
        refs = [ev.normalise(u) for u in urls]
        assert sum(1 for r in refs if r.is_product) == products
        assert sum(1 for r in refs if not r.is_product) == collections


# --------------------------------------------------------------------------
# association, and the basis it is made on
# --------------------------------------------------------------------------

def test_a_collection_handle_matches_the_words_of_its_activity():
    """The strongest basis: the employee's own description contains every
    word of the handle. Not an inference from position."""
    acts = [Act(1, "Account holder tasks"),
            Act(2, "Optimized bathroom lighting collection and blog"),
            Act(3, "Optimized pipe light accessories collection")]
    refs = [ev.normalise(u) for u in URLS_24[:2]]
    assoc, leftover = ev.associate(acts, refs)
    assert assoc[1].basis == ev.BY_DESCRIPTION
    assert assoc[1].refs[0].handle == "bathroom-lighting"
    assert assoc[2].basis == ev.BY_DESCRIPTION
    assert assoc[2].refs[0].handle == "pipe-light-accessories"
    assert assoc[0].refs == [] and leftover == []


def test_a_single_distinctive_word_is_enough():
    """`led-transformers` keeps only {transformers} once the stopword
    `led` goes, and "Published blog for LED Transformers collection" is
    plainly about it."""
    acts = [Act(1, "Published blog for LED Transformers collection")]
    refs = [ev.normalise(UK + "/collections/led-transformers")]
    assoc, _ = ev.associate(acts, refs)
    assert assoc[0].basis == ev.BY_DESCRIPTION


def test_one_short_shared_word_is_not_enough():
    """`wall-light` against an activity that merely says "light" would tie
    almost any page to almost any activity."""
    acts = [Act(1, "Optimized low-CTR Wire Cage Pendant Light collection")]
    refs = [ev.normalise(US + "/collections/wall-light")]
    assoc, leftover = ev.associate(acts, refs)
    assert assoc[0].refs == []
    assert len(leftover) == 1


def test_host_and_count_is_recorded_as_uncertain():
    """"three LEDSone USA products" with exactly three unclaimed US
    product URLs is plausible, not certain - so it is marked REVIEW."""
    acts = [Act(1, "Optimized SEO for three LEDSone USA products")]
    refs = [ev.normalise(u) for u in URLS_24[12:15]]
    assoc, leftover = ev.associate(acts, refs)
    assert assoc[0].basis == ev.BY_HOST_COUNT
    assert assoc[0].is_uncertain is True
    assert len(assoc[0].refs) == 3 and leftover == []


def test_a_count_that_does_not_agree_claims_nothing():
    """On 2026-11-24 two activities claim four and five UK products and
    nine UK product URLs are listed. Which four is unknowable, so
    NEITHER activity takes any - the evidence stays with the day."""
    acts = [Act(4, "Added image alt text to four LEDSone UK products"),
            Act(5, "Fixed missing meta issues on five LEDSone UK products")]
    refs = [ev.normalise(u) for u in URLS_24[2:11]]
    assoc, leftover = ev.associate(acts, refs)
    assert assoc[0].refs == [] and assoc[1].refs == []
    assert len(leftover) == 9


def test_evidence_is_never_spread_to_make_counts_tidy():
    acts = [Act(1, "Did some work")]
    refs = [ev.normalise(u) for u in URLS_24]
    assoc, leftover = ev.associate(acts, refs)
    assert assoc[0].refs == []
    assert len(leftover) == len(URLS_24)


def test_a_us_url_is_not_claimed_by_a_uk_activity():
    acts = [Act(1, "Fixed missing meta issues on three LEDSone UK products")]
    refs = [ev.normalise(u) for u in URLS_24[12:15]]     # all ledsone.us
    assoc, leftover = ev.associate(acts, refs)
    assert assoc[0].refs == []
    assert len(leftover) == 3


# --------------------------------------------------------------------------
# resolution: bundles, ambiguity, and what is never claimed
# --------------------------------------------------------------------------

class FakeWarehouse:
    """The two queries, answered from what the live reads returned."""

    PRODUCTS = {
        "3-way-pendant-light-industrial": [
            ("ENC1637", "LEDSone US"), ("ENC1638", "LEDSone US")],
        "natural-jute-3-light-pendant-light-1223": [
            ("CRFF500BM+WCRNBM3PK", "LEDSone US")],
        "mounting-clip-for-8-x-16mm-led-neon-flex-accessories": [
            ("NFMC8", "LEDSone")],
        "vintage-industrial-style-indoor-single-wall-lights-scone-down-"
        "lights-porch-lamps": [
            ("CRSF100CO+WSST70CO", "LEDSone"),
            ("CRSF100BM+WSST70BM", "LEDSone")],
    }
    COLLECTIONS = {
        "bathroom-lighting": [(111, "Bathroom Lighting", 1, 5)],
        "wall-light": [(201, "Wall Light", 1, 250),
                       (202, "Wall Light", 2, 180),
                       (203, "Wall Light", 3, 90)],
    }

    def __call__(self, sql, params):
        if "shopify_collections" in sql:
            rows = self.COLLECTIONS.get(params["handle"], [])
            return [{"collection_id": a, "title": b, "sub_source": c,
                     "products": d} for a, b, c, d in rows]
        handle = params["prefix"].split("/products/")[1].rstrip("%")
        return [{"sku": s, "channel": c, "site": "UK", "status": "active"}
                for s, c in self.PRODUCTS.get(handle, [])]


@pytest.fixture
def wh():
    return FakeWarehouse()


def test_a_resolved_product_reports_its_sku(wh):
    ref = ev.normalise(UK + "/products/mounting-clip-for-8-x-16mm-led-"
                            "neon-flex-accessories")
    res = ev.resolve(ref, wh)
    assert res.state == ev.REFERENCE_RESOLVED
    assert res.skus == ["NFMC8"]
    assert res.is_ambiguous is False
    assert res.identifier_cell() == "NFMC8"


def test_a_page_the_warehouse_does_not_know_says_so(wh):
    res = ev.resolve(ev.normalise(UK + "/products/not-a-real-handle"), wh)
    assert res.state == ev.REFERENCE_UNRESOLVED
    assert res.identifier_cell() == ""


def test_a_bundle_sku_is_never_a_standalone_match(wh):
    """`CRSF100CO+WSST70CO` is a DIFFERENT listing from `CRSF100CO`.
    BP-273173 asks for the standalone SKU; work on a bundle that
    contains it does not complete that task."""
    ref = ev.normalise(UK + "/products/vintage-industrial-style-indoor-"
                            "single-wall-lights-scone-down-lights-porch-lamps")
    res = ev.resolve(ref, wh)
    assert res.standalone_skus == []
    assert "CRSF100CO+WSST70CO" in res.bundle_skus
    assert "BUNDLE_COMPONENT_ONLY" in res.note
    assert "CRSF100CO" in ev.components("CRSF100CO+WSST70CO")


def test_a_bundle_component_is_not_reported_as_the_sku(wh):
    ref = ev.normalise(US + "/products/natural-jute-3-light-pendant-"
                            "light-1223")
    res = ev.resolve(ref, wh)
    assert res.skus == []
    assert res.identifier_cell() == "CRFF500BM+WCRNBM3PK"
    assert "CRFF500BM" not in res.skus


def test_an_ambiguous_product_url_selects_nothing(wh):
    res = ev.resolve(ev.normalise(US + "/products/3-way-pendant-light-"
                                       "industrial"), wh)
    assert res.is_ambiguous is True
    assert res.skus == ["ENC1637", "ENC1638"]
    assert "AMBIGUOUS_URL" in res.note
    assert "none selected" in res.note


def test_a_duplicate_collection_handle_reports_all_three(wh):
    """`wall-light` is three different collections. Picking one would be
    inventing a relationship."""
    res = ev.resolve(ev.normalise(US + "/collections/wall-light"), wh)
    assert len(res.collections) == 3
    assert res.is_ambiguous is True
    assert "AMBIGUOUS_COLLECTION_HANDLE" in res.note
    assert res.identifier_cell() == "wall-light (collection x3)"


def test_a_single_collection_is_not_called_ambiguous(wh):
    res = ev.resolve(ev.normalise(UK + "/collections/bathroom-lighting"), wh)
    assert res.is_ambiguous is False
    assert res.identifier_cell() == "bathroom-lighting (collection)"


def test_the_weakest_state_wins_for_a_group(wh):
    good = ev.resolve(ev.normalise(UK + "/collections/bathroom-lighting"), wh)
    bad = ev.resolve(ev.normalise(UK + "/products/nope"), wh)
    assert ev.day_state([good]) == ev.REFERENCE_RESOLVED
    assert ev.day_state([good, bad]) == ev.REFERENCE_UNRESOLVED
    assert ev.day_state([]) == ev.NOT_VERIFIABLE


# --------------------------------------------------------------------------
# the two levels that stay out of reach
# --------------------------------------------------------------------------

def test_action_and_completion_are_never_verified():
    """No input reaches them. The warehouse has no change log and names
    no actor, so resolving a URL proves WHICH PAGE, never who changed it
    or when."""
    states = ev.verified_states()
    assert states[ev.ACTION_VERIFIED] == ev.NOT_VERIFIABLE
    assert states[ev.COMPLETION_VERIFIED] == ev.NOT_VERIFIABLE
    assert "NO_CHANGE_AUDIT_AVAILABLE" in states["reason"]


def test_no_resolution_ever_claims_a_content_check(wh):
    """`CONTENT_CHECKED` exists for a fetcher that may earn it. Nothing
    here fetches a page, so nothing here may report one."""
    for url in ALL_URLS:
        res = ev.resolve(ev.normalise(url), wh)
        assert res.state != ev.CONTENT_CHECKED


def test_the_module_never_reads_updated_at():
    """`shopify_listings.updated_at` is a SYNC stamp - a full refresh
    stamped 75,533 of 92,909 rows inside 36 minutes on 2026-11-26. Using
    it as a change time is the specific mistake this forbids."""
    src = Path(ev.__file__).read_text(encoding="utf-8")
    assert "updated_at" not in ev.PRODUCT_SQL
    assert "updated_at" not in ev.COLLECTION_SQL
    assert "sync stamp" in src


def test_the_queries_are_read_only():
    from collector import sources
    for sql in (ev.PRODUCT_SQL, ev.COLLECTION_SQL):
        sources.assert_read_only(sql)


# --------------------------------------------------------------------------
# what reaches the sheet
# --------------------------------------------------------------------------

def test_an_activity_shows_its_identifiers_and_its_urls(wh):
    act = dtr.ActivityFacts(1, "Optimized bathroom lighting collection")
    ref = ev.normalise(UK + "/collections/bathroom-lighting" + UTM)
    act.evidence = [ev.resolve(ref, wh)]
    assert act.identifier_cell() == "bathroom-lighting (collection)"
    assert act.evidence_cell() == UK + "/collections/bathroom-lighting" + UTM
    assert act.evidence_is_uncertain is False


def test_an_inferred_association_is_flagged_to_the_reader():
    act = dtr.ActivityFacts(1, "Optimized SEO for three LEDSone USA products")
    act.association_basis = ev.BY_HOST_COUNT
    assert act.evidence_is_uncertain is True
    act.association_basis = ev.BY_DESCRIPTION
    assert act.evidence_is_uncertain is False


def test_without_a_resolver_nothing_reads_as_checked():
    """A warehouse that cannot be reached must never look like a clean
    result - the same rule as `source_gate` for the task database."""
    acts = [dtr.ActivityFacts(1, "Optimized bathroom lighting collection")]
    state = dtr._attach_evidence(
        acts, [Ev(UK + "/collections/bathroom-lighting")], None)
    assert state == dtr.NOT_VERIFIABLE_NO_RESOLVER
    assert acts[0].evidence_check == dtr.NOT_VERIFIABLE_NO_RESOLVER
    assert acts[0].evidence == []
    assert acts[0].association_basis == ev.BY_DESCRIPTION


def test_an_activity_with_no_evidence_says_that_and_not_not_checked():
    acts = [dtr.ActivityFacts(1, "Account holder tasks")]
    state = dtr._attach_evidence(acts, [], None)
    assert state == dtr.NOT_VERIFIABLE_NO_EVIDENCE
    assert acts[0].evidence_check == dtr.NOT_VERIFIABLE_NO_EVIDENCE


def test_the_resolved_path_sets_a_real_state(wh):
    acts = [dtr.ActivityFacts(1, "Optimized bathroom lighting collection")]
    state = dtr._attach_evidence(
        acts, [Ev(UK + "/collections/bathroom-lighting")], wh)
    assert state == ev.REFERENCE_RESOLVED
    assert acts[0].evidence_check == ev.REFERENCE_RESOLVED
    assert acts[0].evidence[0].ref.handle == "bathroom-lighting"


# --------------------------------------------------------------------------
# the two dates never mix
# --------------------------------------------------------------------------

def test_the_two_pilot_dates_share_no_evidence():
    """Mixing them would credit a day with work done on another."""
    a = {(r.host, r.handle) for r in map(ev.normalise, URLS_24)}
    b = {(r.host, r.handle) for r in map(ev.normalise, URLS_25)}
    assert a & b == set()


def test_one_days_evidence_cannot_reach_another_days_activities(wh):
    """`_attach_evidence` is given one report's activities and that same
    report's evidence; there is no path by which a second date's URLs
    could enter."""
    acts24 = [dtr.ActivityFacts(2, "Optimized bathroom lighting collection")]
    dtr._attach_evidence(acts24, [Ev(u) for u in URLS_25], wh)
    assert acts24[0].evidence == []
    assert acts24[0].evidence_check == dtr.NOT_VERIFIABLE_NO_EVIDENCE


def test_history_is_preserved_by_the_writer_not_by_this_module():
    """The 24 and 25 November rows survive because `dm_dashboard` is a
    HISTORY tab whose blocks merge by work date. Pinned here so a change
    that makes the tab a snapshot fails a test that explains why."""
    from collector import dm_workbook as dw
    assert dw.DASHBOARD_TAB in dw.HISTORY_TABS


# --------------------------------------------------------------------------
# the DM Dashboard calls people by different names
# --------------------------------------------------------------------------

def test_a_member_with_no_dashboard_account_is_not_called_unresolved():
    """Two of the sixteen have no DM Dashboard account at all.

    Reporting that as IDENTITY_UNRESOLVED blames our own matching for
    how the team is set up, and buries the people we genuinely cannot
    resolve among them. They are different facts and read differently.
    """
    class M:
        staff_id, label, is_resolved = 133, "MEMBER_X", True

    days = dtr.assemble_days(
        work_date="2026-11-25", members=[M()], posts=[],
        sheets_by_staff={}, reports_by_staff={}, reviews_by_item={},
        split_posts=lambda rows: ([], [], []),
        is_held=lambda p: False, read_ok="OK", eod_state="OK",
        db_state="OK", validated_at="", format_minutes=lambda m: "",
        no_account={133})
    assert days[0].eod_submitted == dtr.NO_DASHBOARD_ACCOUNT
    assert days[0].eod_submitted != dtr.IDENTITY_UNRESOLVED


def test_an_unknown_identity_still_reads_unresolved():
    """The other branch must survive: a member who SHOULD have an
    account but could not be matched is still a gap in our matching."""
    class M:
        staff_id, label, is_resolved = 999, "MEMBER_Y", True

    days = dtr.assemble_days(
        work_date="2026-11-25", members=[M()], posts=[],
        sheets_by_staff={}, reports_by_staff={}, reviews_by_item={},
        split_posts=lambda rows: ([], [], []),
        is_held=lambda p: False, read_ok="OK", eod_state="OK",
        db_state="OK", validated_at="", format_minutes=lambda m: "",
        no_account=set())
    assert days[0].eod_submitted == dtr.IDENTITY_UNRESOLVED


def test_the_alias_map_is_read_never_guessed():
    """One system drops a letter from a name; another uses a single
    given name where the directory holds the full one. Matching on the
    directory name alone left eleven of sixteen unresolved and every
    EOD column reading NOT VERIFIED for them.

    The resolver still demands an EXACT hit - a near-name match already
    sent one EOD to the wrong person in this project. The config is
    where a human records what exact means, which is why every entry
    carries a basis and a `confirmed` flag.
    """
    from collector import dm_sources as ds

    src = Path(ds.__file__).read_text(encoding="utf-8")
    assert "def dashboard_names" in src
    assert "never guessed" in src.lower() or "READ, never guessed" in src
    # read from the file, never computed from the two name lists
    assert "difflib" not in src and "SequenceMatcher" not in src


def test_a_missing_sources_file_yields_no_aliases_not_a_crash():
    from collector import dm_sources as ds

    class P:
        sources_file = Path("does-not-exist-anywhere.json")

    assert ds.dashboard_names(P()) == {}


# --------------------------------------------------------------------------
# the dashboard says it in the team's own words
# --------------------------------------------------------------------------

def _day(**kw):
    d = dtr.EmployeeDay(work_date=kw.pop("work_date", "2026-11-25"),
                        employee="MEMBER_X", staff_id=51)
    for k, v in kw.items():
        setattr(d, k, v)
    return d


def _check(day):
    from collector import dm_workbook as dw
    row = dtr.dashboard_rows(dw.DASHBOARD_HEADERS, [day])[0]
    return dict(zip(dw.DASHBOARD_HEADERS, row))


def test_proof_attached_reads_evidence_submitted():
    """`REFERENCE_RESOLVED` is a statement about whether a URL matched a
    Shopify record. A lead reading this tab wants to know whether the
    employee attached proof at all."""
    r = _check(_day(eod_submitted="YES",
                    evidence_urls=["https://ledsone.co.uk/products/x"]))
    assert r["Evidence Check"] == dtr.EVIDENCE_SUBMITTED


def test_a_report_with_no_links_reads_no_evidence_submitted():
    r = _check(_day(eod_submitted="YES", evidence_urls=[]))
    assert r["Evidence Check"] == dtr.NO_EVIDENCE_SUBMITTED


def test_an_unreadable_source_is_never_called_missing_evidence():
    """The ordering that matters: a report we could not READ must not be
    reported as a report with no evidence. One is a fact about our
    sources, the other reads as a finding about the employee."""
    for state in (dtr.SOURCE_UNAVAILABLE, dtr.IDENTITY_UNRESOLVED,
                  dtr.NO_DASHBOARD_ACCOUNT):
        r = _check(_day(eod_submitted=state, evidence_urls=[]))
        assert r["Evidence Check"] == dtr.SOURCE_UNAVAILABLE_EVIDENCE, state
        assert r["Evidence Check"] != dtr.NO_EVIDENCE_SUBMITTED


def test_an_unresolved_shopify_link_still_counts_as_proof_attached():
    """Proof was attached; it simply did not match a Shopify record.
    The technical state is kept in Reason rather than dropped."""
    r = _check(_day(eod_submitted="YES",
                    evidence_urls=["https://example.com/thing"]))
    assert r["Evidence Check"] == dtr.EVIDENCE_SUBMITTED
    assert ev.REFERENCE_UNRESOLVED in r["Reason"]


def test_evidence_submitted_is_never_a_verdict_on_the_work():
    """It says proof exists. It does not say the change was made, who
    made it, or that anything passed."""
    r = _check(_day(eod_submitted="YES",
                    evidence_urls=["https://ledsone.co.uk/products/x"]))
    for forbidden in (ev.ACTION_VERIFIED, ev.COMPLETION_VERIFIED,
                      "PASS", "COMPLETE"):
        assert forbidden not in str(r["Evidence Check"])


def test_the_technical_states_are_kept_not_discarded():
    from collector import dm_evidence as _ev
    assert _ev.REFERENCE_RESOLVED and _ev.REFERENCE_UNRESOLVED
    assert dtr.NOT_VERIFIABLE_NO_EVIDENCE


def test_two_dates_are_judged_separately():
    a = _check(_day(work_date="2026-11-24", eod_submitted="YES",
                    evidence_urls=["https://ledsone.co.uk/products/x"]))
    b = _check(_day(work_date="2026-11-25", eod_submitted="YES",
                    evidence_urls=[]))
    assert a["Work Date"] == "2026-11-24"
    assert a["Evidence Check"] == dtr.EVIDENCE_SUBMITTED
    assert b["Work Date"] == "2026-11-25"
    assert b["Evidence Check"] == dtr.NO_EVIDENCE_SUBMITTED


def test_evidence_submitted_is_coloured_green():
    src = (ROOT / "automation" / "sync_dm_workbook.py").read_text(
        encoding="utf-8")
    i = src.find('(GREEN, [')
    j = src.find("]", i)
    assert "EVIDENCE_SUBMITTED" in src[i:j]
    k = src.find('(RED, [')
    assert "NO_EVIDENCE_SUBMITTED" in src[k:src.find("]", k)]


def test_todays_assignments_excludes_what_nobody_received():
    """A gate-held post was never rendered to a sheet, so it was not
    assigned to anyone.

    On 2026-11-26 the tab showed 78 rows while all 78 posts created that
    day were held with `first_shown_at` NULL and `QUALITY_HOLD (MD-094):
    Q19 no objective`. A lead reading it saw a full day's work that had
    reached nobody. The count is not lost - it stays on the 09:00 tab
    under `Held / Never Delivered`.
    """
    src = (ROOT / "automation" / "run_dm_checkpoint.py").read_text(
        encoding="utf-8")
    i = src.find('elif tab.title == "Today\'s Assignments":')
    j = src.find("elif tab.title ==", i + 10)
    assert "if not ds.is_held_or_undelivered(post)" in src[i:j]
    # A process notice is not an assignment either. The six that
    # survived the held-exclusion on 2026-11-26 all read "EOD not
    # delivered by 15:00 today" from `EOD sheet deadline (MD-064)`.
    assert 'post.get("post_class") == ds.WORK' in src[i:j]
    from collector import dm_workbook as dw
    assert "Held / Never Delivered" in dw.spec("09-00 Assignment QA").headers


def test_the_1755_checkpoint_builds_each_tab_in_its_own_shape():
    """Two writers, one shape contract.

    `dm_dashboard` stopped being the wide 25-column audit table on
    2026-11-26 and became twelve plain columns, one row per employee.
    `run_dm_task_report` was updated; the 17:55 checkpoint was not, and
    that evening it used `dtr.build` against the new tab - rewriting the
    header to 10 columns and laying 90 per-activity rows over 16
    employees on the live workbook.
    """
    src = (ROOT / "automation" / "run_dm_checkpoint.py").read_text(
        encoding="utf-8")
    assert "dtr.dashboard_rows(tab.headers, dashboard_days)" in src
    assert "dtr.summary_rows(" in src
    # the audit builder must not be pointed at either reader-facing tab
    i = src.find("tab.title == dw.DASHBOARD_TAB")
    j = src.find("elif tab.title ==", i + 10)
    assert "dtr.build(" not in src[i:j]
