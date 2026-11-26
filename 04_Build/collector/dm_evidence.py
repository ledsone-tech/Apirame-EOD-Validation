"""Shopify evidence in a DM EOD report: normalise, associate, resolve.

An employee's EOD names what she did in prose and then lists the pages she
touched under `## Evidence`. The prose carries no SKU and no BP reference,
so for a long time every activity read `NO_IDENTIFIER_IN_EOD_REPORT` while
thirty-one usable URLs sat parsed in memory one field away.

This module turns those URLs into identifiers. It does three separate
things, and keeping them separate is the point:

  normalise   a URL -> (host, kind, handle), dropping the tracking query
  associate   which ACTIVITY an evidence URL belongs to, and ON WHAT BASIS
  resolve     a handle -> the SKUs or collection the warehouse knows

What it refuses to do
---------------------
Resolving a URL proves WHICH PAGE was referenced. It does not prove the
page was changed, and it does not prove who changed it. `ACTION_VERIFIED`
and `COMPLETION_VERIFIED` are therefore fixed at NOT_VERIFIABLE here, and
`verified_states()` exists so a test can assert no input moves them:

  - `listings.shopify_listings.updated_at` is a SYNC stamp. On 2026-11-26
    a full refresh stamped 75,533 of 92,909 rows inside 36 minutes, against
    ~100 on an ordinary day. It cannot distinguish a change from a sync.
  - nothing in the warehouse records WHO changed a listing. The two tables
    shaped for it - `development.seo_content_log`, which even has
    `developer_key`, `old_value`, `new_value` and `uploaded_at`, and
    `development.channel_listing_status` - are both EMPTY.
  - `inventory.product_history` stopped on 2026-08-26.

`CONTENT_CHECKED` is likewise never emitted by this module. The state
exists because a later fetcher may earn it; nothing here fetches a page,
and a check that did not happen is never reported as one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# -- evidence states -------------------------------------------------------
#: a URL was found in the report and parsed
REFERENCE_FOUND = "REFERENCE_FOUND"
#: and the warehouse knows the page it points at
REFERENCE_RESOLVED = "REFERENCE_RESOLVED"
#: the page's CONTENT was fetched and compared. Never set here.
CONTENT_CHECKED = "CONTENT_CHECKED"
#: no evidence, or no resolver to judge it with
NOT_VERIFIABLE = "NOT_VERIFIABLE"
#: the resolver ran and the warehouse does not know this page
REFERENCE_UNRESOLVED = "REFERENCE_UNRESOLVED"

#: the two that stay out of reach until a change log and an actor exist
ACTION_VERIFIED = "ACTION_VERIFIED"
COMPLETION_VERIFIED = "COMPLETION_VERIFIED"

# -- association bases -----------------------------------------------------
#: the handle's words all appear in the activity's own description. The
#: strongest basis available, and not an inference from position.
BY_DESCRIPTION = "DESCRIPTION_TOKEN_MATCH"
#: the activity names a host and a count, and exactly that many URLs of
#: that host and kind are unclaimed. Plausible, NOT certain -> REVIEW.
BY_HOST_COUNT = "HOST_AND_COUNT_INFERRED"
#: nothing but the order the URLs were written in -> REVIEW.
BY_ORDER = "ORDER_INFERRED"
#: evidence that belongs to the day, not to any one activity
UNASSOCIATED = "UNASSOCIATED"

#: the bases a reader must not take at face value
UNCERTAIN_BASES = (BY_HOST_COUNT, BY_ORDER)

#: a SKU naming several components, e.g. `CRSF100CO+WSST70CO`. It is a
#: DIFFERENT listing from the standalone SKU, so a task naming
#: `CRSF100CO` is not completed by work on a bundle containing it.
BUNDLE_SEPARATOR = "+"

_RE_PATH = re.compile(r"^https?://([^/]+)/(products|collections)/([^/?#]+)",
                      re.I)
_RE_WORD = re.compile(r"[a-z0-9]+")

#: words carried by almost every handle and description; matching on them
#: alone would tie an activity to any page at all.
STOPWORDS = frozenset({
    "the", "and", "for", "with", "a", "an", "of", "to", "in", "on",
    "collection", "collections", "product", "products", "page", "pages",
    "optimized", "optimised", "added", "fixed", "published", "updated",
    "led", "ledsone", "uk", "usa", "us",
})


def tokens(text: str) -> set:
    """Lower-case words worth matching on, stopwords removed."""
    return {w for w in _RE_WORD.findall((text or "").lower())
            if w not in STOPWORDS and len(w) > 2}


@dataclass(frozen=True)
class Ref:
    """One evidence URL, normalised. `source_url` is kept VERBATIM.

    The original is what the employee actually wrote and what a reader
    will paste into a browser to check the work, so it survives
    normalisation rather than being replaced by it.
    """

    source_url: str
    base: str
    host: str
    kind: str          # "products" | "collections"
    handle: str

    @property
    def is_product(self) -> bool:
        return self.kind == "products"


def normalise(url: str) -> Ref | None:
    """`https://host/products/handle?utm_source=...` -> a Ref.

    Returns None for a URL that is not a Shopify product or collection
    page - a blog post or a bare domain is evidence of something, but not
    of a product, and guessing would invent a relationship.
    """
    if not url:
        return None
    base = str(url).split("?")[0].rstrip("/.,;")
    m = _RE_PATH.match(base)
    if not m:
        return None
    host, kind, handle = m.group(1).lower(), m.group(2).lower(), m.group(3)
    return Ref(str(url), base, host, kind, handle.lower())


def is_bundle(sku: str) -> bool:
    return BUNDLE_SEPARATOR in (sku or "")


def components(sku: str) -> list:
    return [p for p in (sku or "").split(BUNDLE_SEPARATOR) if p]


def verified_states() -> dict:
    """The two levels this module cannot reach, and exactly why.

    A function rather than a constant so the reason travels with the
    verdict into the sheet instead of living only in a comment.
    """
    return {
        ACTION_VERIFIED: NOT_VERIFIABLE,
        COMPLETION_VERIFIED: NOT_VERIFIABLE,
        "reason": ("NO_CHANGE_AUDIT_AVAILABLE: shopify_listings.updated_at "
                   "is a sync stamp (75533 rows in one refresh on "
                   "2026-11-26), seo_content_log and channel_listing_status "
                   "are empty, product_history ends 2026-08-26, and no "
                   "table records who changed a listing"),
    }


# --------------------------------------------------------------------------
# association: which activity does this URL belong to
# --------------------------------------------------------------------------

#: an activity description that names a count, e.g.
#: "Added image alt text to four LEDSone UK products"
_COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
           "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def stated_count(text: str) -> int | None:
    """How many items the activity itself claims, or None."""
    low = (text or "").lower()
    for word, n in _COUNTS.items():
        if re.search(r"\b%s\b" % word, low):
            return n
    m = re.search(r"\b(\d{1,2})\b", low)
    return int(m.group(1)) if m else None


def _host_matches(ref: "Ref", text: str) -> bool:
    """Does the activity name the site this URL is on?

    `ledsone.us` is written "LEDSone USA" in prose. Only an EXPLICIT
    mention counts: reading silence as a match for the default host would
    let every unqualified activity claim every UK URL.
    """
    low = " %s " % (text or "").lower()
    if ref.host.endswith(".us"):
        return "usa" in low or "ledsone us" in low or " us " in low
    return "uk" in low


@dataclass
class Association:
    """One activity's evidence, and how confident the tie-up is."""

    activity_index: int
    refs: list = field(default_factory=list)
    basis: str = UNASSOCIATED

    @property
    def is_uncertain(self) -> bool:
        return self.basis in UNCERTAIN_BASES


def associate(activities: list, refs: list) -> tuple:
    """Tie evidence URLs to the activities that produced them.

    Returns `(associations, leftover_refs)`.

    The `## Evidence` section is a FLAT list - checked against both pilot
    dates rather than assumed. On 2026-11-24 one label line precedes
    fifteen URLs; on 2026-11-25 sixteen URLs precede two label lines.
    Those labels belong to activities that have NO URL (account-holder
    work, a call with the TL), so they are not group headings and there
    is no explicit per-activity structure to read.

    Association is therefore attempted in descending order of trust, and
    the basis is always recorded:

      1. DESCRIPTION_TOKEN_MATCH - every word of the handle appears in
         the activity's own description. `pipe-light-accessories` against
         "Optimized pipe light accessories collection" is the employee's
         own statement, not our guess. All six collection URLs across the
         two pilot dates associate this way.
      2. HOST_AND_COUNT_INFERRED - the activity says "three LEDSone USA
         products" and exactly three unclaimed US product URLs remain.
      3. ORDER_INFERRED - nothing but position. Not applied here; the
         constant exists so a caller that wants it must name it.

    Anything still unclaimed stays with the DAY. Evidence is never spread
    across activities to make the counts come out even.
    """
    out = [Association(getattr(a, "index", i + 1))
           for i, a in enumerate(activities)]
    remaining = list(refs)

    # -- 1. the handle's own words appear in the description -----------
    for act, assoc in zip(activities, out):
        desc = tokens(getattr(act, "description", ""))
        if not desc:
            continue
        for ref in list(remaining):
            ht = tokens(ref.handle)
            # Two meaningful words, all present: one shared SHORT word
            # ("light", "wall") would tie almost any page to almost any
            # activity. A single long word is allowed because it is
            # distinctive on its own - `led-transformers` reduces to
            # {transformers} once the stopword `led` is dropped, and
            # "Published blog for LED Transformers collection" is plainly
            # about it. Eight characters is the floor.
            long_enough = len(ht) == 1 and len(next(iter(ht), "")) >= 8
            if ht and (len(ht) >= 2 or long_enough) and ht <= desc:
                assoc.refs.append(ref)
                assoc.basis = BY_DESCRIPTION
                remaining.remove(ref)

    # -- 2. the activity names a host and a count ----------------------
    for act, assoc in zip(activities, out):
        if assoc.refs:
            continue
        desc = getattr(act, "description", "")
        want = stated_count(desc)
        if not want:
            continue
        pool = [r for r in remaining
                if r.is_product and _host_matches(r, desc)]
        if len(pool) == want:
            assoc.refs.extend(pool)
            assoc.basis = BY_HOST_COUNT
            for r in pool:
                remaining.remove(r)

    return out, remaining


# --------------------------------------------------------------------------
# resolution: what the warehouse knows about a handle
# --------------------------------------------------------------------------

PRODUCT_SQL = """
SELECT sl.sku, sl.channel, sl.site, sl.status
  FROM listings.shopify_listings sl
 WHERE sl.listing_url LIKE %(prefix)s
"""

COLLECTION_SQL = """
SELECT c.collection_id, c.title, c.sub_source,
       count(cp.product_id) AS products
  FROM listings.shopify_collections c
  LEFT JOIN listings.shopify_collection_products cp
         ON cp.collection_id = c.collection_id
 WHERE c.handle = %(handle)s
 GROUP BY c.collection_id, c.title, c.sub_source
"""


@dataclass
class Resolution:
    """What a single evidence URL resolved to."""

    ref: "Ref"
    state: str = NOT_VERIFIABLE
    skus: list = field(default_factory=list)
    bundle_skus: list = field(default_factory=list)
    channels: list = field(default_factory=list)
    collections: list = field(default_factory=list)
    note: str = ""

    @property
    def is_ambiguous(self) -> bool:
        """More than one distinct target. REPORTED, never resolved on the
        reader's behalf by picking one."""
        return (len(self.skus) + len(self.bundle_skus) > 1
                or len(self.collections) > 1)

    @property
    def standalone_skus(self) -> list:
        """SKUs that are the product itself, not a bundle containing it."""
        return [s for s in self.skus if not is_bundle(s)]

    def identifier_cell(self) -> str:
        """What the sheet shows in `Matching Identifier`."""
        if self.collections:
            n = len(self.collections)
            return "%s (collection%s)" % (
                self.ref.handle, "" if n == 1 else " x%d" % n)
        shown = self.standalone_skus or self.bundle_skus
        if not shown:
            return ""
        head = ", ".join(sorted(shown)[:3])
        extra = len(shown) - 3
        return head + (" +%d more" % extra if extra > 0 else "")


def resolve(ref: "Ref", query) -> Resolution:
    """Resolve one Ref through a read-only `query(sql, params) -> rows`.

    `query` is injected rather than opened here, so the caller owns the
    connection and this stays testable without a database.
    """
    res = Resolution(ref=ref, state=REFERENCE_FOUND)
    if ref.is_product:
        prefix = "https://%s/products/%s%%" % (ref.host, ref.handle)
        for r in query(PRODUCT_SQL, {"prefix": prefix}):
            sku = (r.get("sku") or "").strip()
            if sku:
                bucket = res.bundle_skus if is_bundle(sku) else res.skus
                if sku not in bucket:
                    bucket.append(sku)
            ch = (r.get("channel") or "").strip()
            if ch and ch not in res.channels:
                res.channels.append(ch)
        res.skus.sort()
        res.bundle_skus.sort()
    else:
        res.collections = [
            {"collection_id": r.get("collection_id"),
             "title": r.get("title"),
             "sub_source": r.get("sub_source"),
             "products": r.get("products")}
            for r in query(COLLECTION_SQL, {"handle": ref.handle})]

    found = bool(res.skus or res.bundle_skus or res.collections)
    res.state = REFERENCE_RESOLVED if found else REFERENCE_UNRESOLVED

    notes = []
    if res.is_ambiguous:
        if res.collections:
            notes.append("AMBIGUOUS_COLLECTION_HANDLE=%d collections share "
                         "this handle; none selected" % len(res.collections))
        else:
            notes.append("AMBIGUOUS_URL=%d listings on %s; none selected"
                         % (len(res.skus) + len(res.bundle_skus),
                            ", ".join(res.channels) or "unknown channel"))
    if res.bundle_skus and not res.standalone_skus:
        notes.append("BUNDLE_COMPONENT_ONLY=this page sells bundle SKUs; a "
                     "task naming a standalone SKU is NOT completed by it")
    res.note = "; ".join(notes)
    return res


def day_state(resolutions: list) -> str:
    """One evidence state for a whole activity or day.

    The weakest honest answer wins: a day with ten resolved URLs and one
    that the warehouse does not know is not a fully resolved day.
    """
    if not resolutions:
        return NOT_VERIFIABLE
    states = {r.state for r in resolutions}
    if REFERENCE_UNRESOLVED in states:
        return REFERENCE_UNRESOLVED
    if states == {REFERENCE_RESOLVED}:
        return REFERENCE_RESOLVED
    return REFERENCE_FOUND
