"""Summary figures for the 15-00 EOD Validation panel.

Four rules decide everything here, and each one exists because the
obvious shortcut produces a confident wrong number.

**A blank is not a zero.** `Tasks in scope` empty means the worksheet
did not state it, which is not the same as "no tasks". Every total
therefore carries how many rows it was computed from, and a total with
any row missing says so rather than reading as complete. This is the
house rule - missing data is NOT VERIFIED, never zero - applied to
arithmetic.

**Rows are not people.** The panel used to show the row count under the
label "Employees". Across three work dates, five people produce fifteen
rows, and the card read `15`. Distinct names are counted instead, and
the row count is kept as its own figure.

**A total across dates is not today's total.** With no date chosen, the
worksheet holds every date it has ever held, and summing `Tasks in
scope` over all of them and calling it today's assigned work overstates
it by however many days are in view. Each card names its own scope, and
when more than one date is in view the totals say `across N dates`.

**Only the worksheet's own decisions.** `Decision` holds values like
`DONE_WITHOUT_PROOF`, `NO_UPDATE_FOUND`, `PARTIAL_EVIDENCE` and
`SOURCE_UNAVAILABLE`. There is no PASS, no FAIL and no REVIEW on this
worksheet, so none is invented: the real distribution is reported, and
`SOURCE_UNAVAILABLE` is never folded into a "not done" bucket, because
a feed that did not answer is a different fact from work that was not
done.

`Claimed done` is also never reported as completion. It sits beside
`Verified completed` precisely so the gap between them is visible.
"""
from __future__ import annotations

from dataclasses import dataclass, field

TAB = "15-00 EOD Validation"

#: The worksheet's own column names. Nothing here is computed from a
#: column this module invented; if the worksheet drops one, the figure
#: that needs it reports NOT STATED rather than guessing.
C_DATE = "Work Date"
C_PERSON = "Employee"
C_SCOPE = "Tasks in scope"
C_CLAIMED = "Claimed done"
C_VERIFIED = "Verified completed"
C_EV_GIVEN = "Evidence provided"
C_EV_CHECKED = "Evidence checked"
C_OVERDUE = "Overdue"
C_DECISION = "Decision"

#: A decision that means the source did not answer. Kept apart from
#: every other count, in both directions: it is not a failure and it is
#: not a success.
SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"

NOT_STATED = "NOT STATED"


@dataclass(frozen=True)
class Total:
    """A sum, and how much of the column it could actually see."""

    column: str
    total: int = 0
    counted: int = 0
    blank: int = 0
    unreadable: int = 0

    @property
    def present(self) -> bool:
        """Whether any row stated a number at all."""
        return self.counted > 0

    @property
    def complete(self) -> bool:
        return self.present and not self.blank and not self.unreadable

    @property
    def value(self) -> str:
        if not self.present:
            return NOT_STATED
        if isinstance(self.total, float):
            return f"{self.total:.2f}".rstrip("0").rstrip(".")
        return str(self.total)

    @property
    def gap_note(self) -> str:
        """What the total could not see, in words, or empty."""
        missing = self.blank + self.unreadable
        if not self.present:
            return f"no row states {self.column}"
        if not missing:
            return ""
        return (f"from {self.counted} of {self.counted + missing} rows; "
                f"{missing} did not state it")


@dataclass(frozen=True)
class Kpi:
    """One card. `tone` maps onto the host's existing pill classes."""

    label: str
    value: str
    note: str = ""
    tone: str = ""
    detail: str = ""

    @property
    def is_absent(self) -> bool:
        return self.value == NOT_STATED


@dataclass(frozen=True)
class Summary:
    scope_label: str = ""
    single_date: bool = False
    dates: tuple = ()
    rows: int = 0
    people: int = 0
    cards: tuple = ()
    decisions: tuple = ()
    totals: dict = field(default_factory=dict)
    available: bool = False

    @property
    def has_cards(self) -> bool:
        return bool(self.cards)


def _number(text):
    """The cell as an int, or None when it does not state one.

    None is the whole point: it is what keeps a blank out of a sum
    instead of adding nothing and silently lowering the average.
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    cleaned = raw.replace(",", "")
    try:
        return int(cleaned)
    except ValueError:
        pass
    try:
        # A worksheet writes 3.0 where it means 3, and 7.5 where it
        # really means seven and a half - Total Reported Hours is
        # decimal. Returning None for the second would report a stated
        # column as NOT STATED, which is the opposite of the rule.
        as_float = float(cleaned)
    except ValueError:
        return None
    return int(as_float) if as_float.is_integer() else as_float


def total_of(rows, column: str) -> Total:
    """Sum one column, counting what it could not read."""
    total = counted = blank = unreadable = 0
    for row in rows:
        if column not in row:
            continue
        raw = str(row.get(column, "") or "").strip()
        if not raw:
            blank += 1
            continue
        value = _number(raw)
        if value is None:
            unreadable += 1
            continue
        total += value
        counted += 1
    return Total(column=column, total=total, counted=counted,
                 blank=blank, unreadable=unreadable)


def _scope(rows, chosen_date: str):
    """The work dates in view, and how to describe them honestly."""
    dates = []
    for row in rows:
        value = str(row.get(C_DATE, "") or "").strip()
        if value and value not in dates:
            dates.append(value)
    dates.sort()
    chosen = (chosen_date or "").strip()
    if chosen:
        return chosen, True, tuple(dates)
    if len(dates) == 1:
        return dates[0], True, tuple(dates)
    if not dates:
        return "no dated row", False, ()
    return (f"across {len(dates)} dates ({dates[0]} to {dates[-1]})",
            False, tuple(dates))


def decision_counts(rows) -> tuple:
    """The worksheet's own decisions, commonest first.

    No value is renamed, merged or ranked. `SOURCE_UNAVAILABLE` is
    marked so a template can show it apart, because it describes the
    feed and not the person.
    """
    counts = {}
    for row in rows:
        value = str(row.get(C_DECISION, "") or "").strip()
        if not value:
            value = NOT_STATED
        counts[value] = counts.get(value, 0) + 1
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return tuple({
        "decision": name,
        "count": number,
        "is_source": name == SOURCE_UNAVAILABLE,
        "is_absent": name == NOT_STATED,
    } for name, number in ordered)


def validation_kpis(table, chosen_date: str = "") -> Summary:
    """Summarise the rows the reader is actually allowed to see.

    `table` has already been filtered and, for a SELF reader, narrowed
    by `ph_tabs.narrow`. Computing from it rather than from the whole
    worksheet is what keeps a role's totals inside its own scope.
    """
    if table is None or not getattr(table, "ok", False):
        return Summary()
    if getattr(table, "tab", "") != TAB:
        return Summary()

    rows = tuple(getattr(table, "rows", ()) or ())
    if not rows:
        return Summary(available=True)

    scope_label, single_date, dates = _scope(rows, chosen_date)
    people = len({str(r.get(C_PERSON, "") or "").strip()
                  for r in rows if str(r.get(C_PERSON, "") or "").strip()})

    scope = total_of(rows, C_SCOPE)
    claimed = total_of(rows, C_CLAIMED)
    verified = total_of(rows, C_VERIFIED)
    given = total_of(rows, C_EV_GIVEN)
    checked = total_of(rows, C_EV_CHECKED)
    overdue = total_of(rows, C_OVERDUE)

    #: Spelt out on every total, so no card can be quoted as "today's"
    #: when several days are in view.
    span = ("on this date" if single_date
            else f"across {len(dates)} dates")

    cards = [
        Kpi("Employees", str(people),
            f"distinct names, {span}",
            detail=f"{len(rows)} row(s) in view"),
        Kpi("Validation records", str(len(rows)),
            f"rows {span}",
            detail="one row per employee per work date"),
        Kpi("Assigned tasks", scope.value,
            scope.gap_note or f"{C_SCOPE}, {span}",
            tone="" if scope.complete else "warn",
            detail=f"summed from the worksheet column {C_SCOPE!r}"),
        Kpi("Claimed done", claimed.value,
            claimed.gap_note or f"claimed, not verified, {span}",
            detail="what the employee reported, not a verification"),
        Kpi("Verified completed", verified.value,
            verified.gap_note or f"independently verified, {span}",
            tone=_verified_tone(claimed, verified),
            detail="never equal to Claimed done by assumption"),
        Kpi("Evidence provided", given.value,
            given.gap_note or f"a proof link exists, {span}",
            detail="a link existing is not a link checked"),
        Kpi("Evidence checked", checked.value,
            checked.gap_note or f"someone opened it, {span}",
            tone=_evidence_tone(given, checked),
            detail="the only one of the two that means verification"),
        Kpi("Overdue", overdue.value,
            overdue.gap_note or f"{C_OVERDUE}, {span}",
            tone="warn" if overdue.present and overdue.total else "",
            detail=("the worksheet's own Overdue column. Timeliness is "
                    "not on this worksheet; it is on EOD Summary.")),
    ]

    return Summary(
        scope_label=scope_label,
        single_date=single_date,
        dates=dates,
        rows=len(rows),
        people=people,
        cards=tuple(cards),
        decisions=decision_counts(rows),
        totals={"scope": scope, "claimed": claimed, "verified": verified,
                "evidence_provided": given, "evidence_checked": checked,
                "overdue": overdue},
        available=True,
    )


def _verified_tone(claimed: Total, verified: Total) -> str:
    """Warn when work was claimed and none of it was verified.

    Not a judgement on the employee: it is a judgement on the evidence
    chain, which is what this panel is for.
    """
    if not verified.present or not claimed.present:
        return ""
    if claimed.total and not verified.total:
        return "warn"
    return ""


def _evidence_tone(given: Total, checked: Total) -> str:
    if not given.present or not checked.present:
        return ""
    if given.total and not checked.total:
        return "warn"
    return ""


# --- the other five tabs ----------------------------------------------------
#
# One engine, five specs. The alternative - a bespoke card set per tab -
# is what produced "Columns 23" and "Source OK" as summary figures on
# four of the six: cards that fill the row without answering anything.
#
# A spec names only columns the worksheet really has. Where a tab has no
# honest number for an idea, it gets no card for it rather than a
# plausible one: `Today's Assignments` is one row per task and carries
# no counts at all, so it reports what it is - tasks, people, and the
# distribution of its own result columns.

@dataclass(frozen=True)
class TabSpec:
    """What this worksheet can honestly be summarised by."""

    person: str = ""
    unit: str = "row"
    unit_plural: str = "rows"
    totals: tuple = ()
    distributions: tuple = ()


SPECS = {
    "Today's Assignments": TabSpec(
        person="Employee", unit="task", unit_plural="tasks",
        distributions=("Verification Result", "Employee Sheet Visibility",
                       "PostgreSQL Status")),
    "09-00 Assignment QA": TabSpec(
        person="Employee", unit="record", unit_plural="records",
        totals=(("Tasks in scope", "Total Tasks in Scope",
                 "the 09:00 snapshot, not the 15:00 one"),
                ("New today", "New Assignments Today",
                 "assigned on this work date"),
                ("Open actionable", "Open Actionable Tasks", ""),
                ("Overdue", "Overdue Tasks", "")),
        distributions=("Assignment QA Result", "Feed Health")),
    "Escalation History": TabSpec(
        person="Employee", unit="escalation", unit_plural="escalations",
        distributions=("State", "Tier", "Trigger")),
    "EOD Summary": TabSpec(
        person="Employee Name", unit="submission", unit_plural="submissions",
        totals=(("Assigned tasks", "Assigned Task Count", ""),
                ("Claimed done", "Claimed Done",
                 "claimed, not verified"),
                ("In progress", "In Progress", ""),
                ("Blocked", "Blocked", ""),
                ("Proof provided", "Proof Provided Count",
                 "a proof exists, not that it was checked"),
                ("Missing proof", "Missing Proof Count", ""),
                ("Reported hours", "Total Reported Hours",
                 "as reported by the employee")),
        # Timeliness really is on THIS worksheet, which is why it is
        # summarised here and not on 15-00 EOD Validation.
        distributions=("Timeliness", "EOD Submission Status",
                       "Validation Result", "Evidence Verification")),
}


def distribution(rows, column: str) -> tuple:
    """One column's values, counted, commonest first, never renamed."""
    counts = {}
    for row in rows:
        if column not in row:
            continue
        value = str(row.get(column, "") or "").strip() or NOT_STATED
        counts[value] = counts.get(value, 0) + 1
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return tuple({
        "decision": name,
        "count": number,
        "is_source": name.upper() in (SOURCE_UNAVAILABLE, "UNAVAILABLE"),
        "is_absent": name == NOT_STATED,
    } for name, number in ordered)


def kpis_for(table, chosen_date: str = "") -> Summary:
    """Summarise any of the six tabs, by the same four rules.

    The validation tab keeps its own hand-written card set because its
    claimed/verified and provided/checked pairings carry meaning that a
    generic spec would flatten into eight equal-looking totals.
    """
    if table is None or not getattr(table, "ok", False):
        return Summary()
    tab = getattr(table, "tab", "")
    if tab == TAB:
        return validation_kpis(table, chosen_date=chosen_date)
    spec = SPECS.get(tab)
    if spec is None:
        return Summary()

    rows = tuple(getattr(table, "rows", ()) or ())
    if not rows:
        return Summary(available=True)

    scope_label, single_date, dates = _scope(rows, chosen_date)
    span = "on this date" if single_date else f"across {len(dates)} dates"

    people = 0
    if spec.person:
        people = len({str(r.get(spec.person, "") or "").strip()
                      for r in rows
                      if str(r.get(spec.person, "") or "").strip()})

    cards = [Kpi(spec.unit_plural.capitalize(), str(len(rows)),
                 f"{spec.unit_plural} {span}")]
    if spec.person:
        cards.append(Kpi("Employees", str(people),
                         f"distinct names, {span}"))

    totals = {}
    for label, column, note in spec.totals:
        got = total_of(rows, column)
        totals[column] = got
        cards.append(Kpi(label, got.value,
                         got.gap_note or (f"{note}, {span}" if note
                                          else f"{column}, {span}"),
                         tone="" if got.complete else "warn",
                         detail=f"summed from {column!r}"))

    groups = []
    for column in spec.distributions:
        values = distribution(rows, column)
        if values:
            groups.append({"column": column, "values": values})

    return Summary(
        scope_label=scope_label, single_date=single_date, dates=dates,
        rows=len(rows), people=people, cards=tuple(cards),
        decisions=groups[0]["values"] if groups else (),
        totals=totals, available=True)


def groups_for(table) -> tuple:
    """Every distribution this tab reports, for the template."""
    tab = getattr(table, "tab", "")
    if tab == TAB:
        return ({"column": C_DECISION,
                 "values": decision_counts(table.rows)},) \
            if getattr(table, "ok", False) and table.rows else ()
    spec = SPECS.get(tab)
    if spec is None or not getattr(table, "ok", False):
        return ()
    out = []
    for column in spec.distributions:
        values = distribution(table.rows or (), column)
        if values:
            out.append({"column": column, "values": values})
    return tuple(out)
