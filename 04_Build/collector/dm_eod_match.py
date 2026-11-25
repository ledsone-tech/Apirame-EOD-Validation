"""Match assigned tasks to DM Dashboard EOD activities, on identifiers only.

Why this module exists
----------------------
The matching used to live inside `automation/run_dm_eod_validation.py`, which
made it unreachable from `automation/run_dm_checkpoint.py` - the runner that
actually publishes the `15-00 EOD Validation` tab. Copying it into the second
caller would have given the project two opinions about whether an EOD line
describes an assigned task, and they would have drifted on the first change.
S2: extend the nearest existing capability, never duplicate it.

The rule, and why it is this narrow
-----------------------------------
A match requires a shared **identifier** - a SKU-shaped token - present on
both sides. Wording similarity is deliberately NOT evidence: "updated the
meta description" appears on an assigned task and in an EOD report written by
someone who updated a different page's meta description, and treating that as
a match would manufacture completions nobody did.

So the output is counts and pairs for a human to investigate, never a verdict.
An unmatched item means "no identifier tied these together", which is a
reporting state (`UNMATCHED_ASSIGNED` / `UNMATCHED_EOD_ACTIVITY`), not a
finding about the employee. A report with no identifiers at all - plenty are
written in prose - yields zero matches and every item unmatched, and that is
the honest answer rather than a reason to loosen the rule.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: A SKU-shaped token: five or more capitals/digits, optionally joined by `+`
#: for a bundle. Deliberately not a word matcher.
RE_SKU = re.compile(r"\b[A-Z0-9]{5,}(?:\+[A-Z0-9]{4,})*\b")

#: Tokens that match the SKU shape but are English or a platform name. They
#: would otherwise match almost every report and every task.
SKU_STOPWORDS = frozenset({
    "STEADY", "SHOPIFY", "FACEBOOK", "URGENT", "SHOPIFYGB",
})


def sku_tokens(text: str) -> set[str]:
    """The identifier-shaped tokens in `text`.

    A token must contain at least one digit: an all-letter run of capitals is
    a heading or an acronym, not a product identifier.
    """
    return {t for t in RE_SKU.findall(text or "")
            if t not in SKU_STOPWORDS and re.search(r"\d", t)}


@dataclass
class MatchResult:
    """What the identifier comparison found. Counts, never a verdict."""

    #: (assigned item key, the token that tied it to the report).
    pairs: list[tuple[object, str]] = field(default_factory=list)
    #: Assigned items with no identifier found anywhere in the report.
    unmatched_assigned: int = 0
    #: EOD activities whose identifiers appear in no assigned task.
    unmatched_eod: int = 0
    #: True when neither side carried any identifier at all, so the
    #: comparison could not run. Distinct from "ran and found nothing".
    no_identifiers: bool = False
    #: Whether each side carried any identifier at all. Tracked separately
    #: because they answer different questions and only one is usually
    #: missing: Digital Marketing SEO tasks are written in prose with no SKU
    #: anywhere, so `assigned_has_identifiers` is False for them and the
    #: unmatched count is then a statement about the SOURCE, not about the
    #: employee. A caller that prints `25 unmatched` in that case makes a
    #: source limitation look like a person's failure.
    assigned_has_identifiers: bool = False
    eod_has_identifiers: bool = False

    @property
    def comparable(self) -> bool:
        """Could the comparison actually run on both sides?"""
        return self.assigned_has_identifiers and self.eod_has_identifiers

    @property
    def matched_keys(self) -> set:
        return {k for k, _ in self.pairs}

    @property
    def matched(self) -> int:
        return len(self.matched_keys)


def match(assigned: list[tuple[object, str]],
          eod_activity_texts: list[str],
          report_blob: str | None = None) -> MatchResult:
    """Compare assigned tasks with EOD activities on identifiers.

    `assigned` is (key, text) pairs - the key is whatever the caller uses to
    identify the task, normally a post id. `eod_activity_texts` are the
    parsed EOD task descriptions. `report_blob` is the whole report body,
    used for the assigned side because an identifier is often mentioned in
    the report's prose or evidence list rather than inside a task row; it
    falls back to the activity texts joined when not supplied.

    Comparison is case-insensitive. Nothing is mutated.
    """
    blob = (report_blob if report_blob is not None
            else " ".join(eod_activity_texts)).lower()
    assigned_blob = " ".join(t or "" for _, t in assigned).lower()

    pairs: list[tuple[object, str]] = []
    for key, text in assigned:
        for tok in sorted(sku_tokens(text)):
            if tok.lower() in blob:
                pairs.append((key, tok))

    matched_keys = {k for k, _ in pairs}
    unmatched_assigned = sum(1 for key, _ in assigned if key not in matched_keys)

    unmatched_eod = 0
    for text in eod_activity_texts:
        toks = sku_tokens(text)
        if not any(tok.lower() in assigned_blob for tok in toks):
            unmatched_eod += 1

    any_assigned_tokens = any(sku_tokens(t) for _, t in assigned)
    any_eod_tokens = any(sku_tokens(t) for t in eod_activity_texts)

    return MatchResult(
        pairs=pairs,
        unmatched_assigned=unmatched_assigned,
        unmatched_eod=unmatched_eod,
        no_identifiers=not any_assigned_tokens and not any_eod_tokens,
        assigned_has_identifiers=any_assigned_tokens,
        eod_has_identifiers=any_eod_tokens,
    )
