"""Who clicked Publish, and whether the button may act on it.

Why this file exists
--------------------
`09_Documentation/dm_queue_request.gs` has always recorded
`Session.getActiveUser().getEmail()` in the request tab's `Requested By`
column, and `publish_request_worker` has always written it into an audit
line and then authorised something else: the queue row's `Publisher`
CELL. Those are different questions. Anybody with edit access to the DM
workbook could type an approved publisher's name into that cell, click
Publish, and send a task to an employee under somebody else's authority
- and the only trace would be an address nothing compared against
anything.

`task_queue.authorise_click` closes it, and these tests pin the four
refusals the requirement names (blank, unregistered, unapproved,
mismatched) plus the two properties that make the gate safe to add:

* a registered address **grants nothing**. `Publisher.authorised` does
  not consult it, so the overlay cannot approve anybody by supplying
  one, and the 17:45 / 08:30 scheduled passes - which have no human in
  them and no address to offer - are unaffected.
* an **approved publisher with no address on file** is refused at the
  button rather than waved through. That is why Muguntha's address was
  read out of the authoritative record when the check went in: adding
  the gate would otherwise have silently withdrawn an approval the
  account owner had already given.

Every address in this file is synthetic. The real ones live in the
standing overlay outside the repository, where CLAUDE.md requires them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import publish_profile as pp            # noqa: E402
from collector import task_queue as tq                 # noqa: E402

#: Synthetic, and deliberately not of the company's shape.
LEAD_MAIL = "Lead.Account@example.invalid"
DM_MAIL = "second.publisher@example.invalid"
STRANGER = "someone.else@example.invalid"


def overlay(tmp_path, entries) -> Path:
    f = tmp_path / "dm_publishers.json"
    f.write_text(json.dumps({"publishers": entries}), encoding="utf-8")
    return f


def dm_config(tmp_path, entries):
    return tq.load_pilot_config(path=pp.DM.config_file,
                                overlay=overlay(tmp_path, entries))


def approved(label, mail, *, at="2026-12-03"):
    return {"label": label, "approved_by": "Account owner",
            "approved_at": at, "session_emails": [mail]}


@pytest.fixture
def cfg(tmp_path):
    """Both DM publishers approved, each with one registered account."""
    return dm_config(tmp_path, [approved("Muguntha", LEAD_MAIL),
                                approved("Dilaksi", DM_MAIL)])


# -- the shipped configuration -------------------------------------------

def test_the_shipped_config_names_dilaksi_with_the_verified_staff_id():
    """Her identity is in the repository; her approval never is.

    staff 51 is the only Digital Marketing row for that name in
    `staging_ai.v_staff_directory`, and `management_aios
    .staff_dashboard_records` id 51 agrees on name, staff code, joined
    date and designation. The id is pinned here because an overlay can
    never supply one, so a wrong id here could never be corrected from
    outside the repository - it would simply authorise the wrong person.
    """
    shipped = tq.load_pilot_config(path=pp.DM.config_file,
                                   use_overlay=False)
    dilaksi = next(p for p in shipped.publishers if p.label == "Dilaksi")
    assert dilaksi.staff_id == 51
    assert dilaksi.candidate_staff_id is None, (
        "a candidate id never authorises; hers is resolved, not a guess")
    assert dilaksi.staff_id in shipped.roster, (
        "a publisher who is also a roster member; this adds no account")


def test_the_shipped_config_still_approves_nobody():
    """Four publishers named, none approved, no address committed."""
    shipped = tq.load_pilot_config(path=pp.DM.config_file,
                                   use_overlay=False)
    assert {p.label for p in shipped.publishers} == {
        "Muguntha", "Dilaksi", "Sathees", "MD"}
    assert tq.authorised_publishers(shipped) == []
    assert all(p.approved_by is None for p in shipped.publishers)
    assert all(p.session_emails == () for p in shipped.publishers), (
        "CLAUDE.md forbids committing staff names, and an address is a "
        "name plus a live credential")


# -- the approval, and what it does and does not do ----------------------

def test_the_overlay_approves_dilaksi_without_touching_the_repository(cfg):
    assert sorted(p.label for p in tq.authorised_publishers(cfg)) == [
        "Dilaksi", "Muguntha"]
    assert tq.resolve_publisher(cfg, 51).allowed is True
    assert tq.resolve_publisher(cfg, 24).allowed is True, (
        "the existing publisher's permission is preserved")


def test_an_address_alone_approves_nobody(tmp_path):
    """The load-bearing property. An overlay entry that carries only an
    address is skipped exactly as a half-filled approval is, so the new
    field cannot become a second way to authorise somebody."""
    cfg = dm_config(tmp_path, [
        {"label": "Dilaksi", "session_emails": [DM_MAIL]}])
    assert tq.authorised_publishers(cfg) == []
    assert tq.resolve_session_email(cfg, DM_MAIL).allowed is False


def test_an_address_cannot_invent_a_publisher(tmp_path):
    """An address for somebody the config does not name reaches nothing,
    and an address for MD - who has no staff record at all, only
    authority citations - still authorises nobody. B-07 again."""
    cfg = dm_config(tmp_path, [approved("Someone Else", STRANGER),
                               approved("MD", STRANGER)])
    assert tq.authorised_publishers(cfg) == []
    assert [p.label for p in cfg.publishers] == [
        "Muguntha", "Dilaksi", "Sathees", "MD"]
    assert tq.resolve_session_email(cfg, STRANGER).allowed is False
    assert next(p for p in cfg.publishers
                if p.label == "MD").staff_id is None


def test_the_scheduled_passes_do_not_need_an_address(tmp_path):
    """`resolve_publisher` is what the 17:45 and 08:30 passes call, and
    it must keep working for a publisher with no account on file -
    otherwise adding this gate would quietly stop Team 18 too."""
    cfg = dm_config(tmp_path, [
        {"label": "Dilaksi", "approved_by": "Account owner",
         "approved_at": "2026-12-03"}])
    assert tq.resolve_publisher(cfg, 51).allowed is True
    # ... and yet the button refuses her, because nothing can say the
    # click came from her.
    assert tq.resolve_session_email(cfg, DM_MAIL).state == \
        tq.SESSION_UNREGISTERED


# -- the four refusals the requirement names -----------------------------

def test_a_blank_session_identity_is_refused(cfg):
    """Apps Script returns '' when it cannot see the signed-in account."""
    for blank in ("", "   ", None):
        d = tq.authorise_click(cfg, session_email=blank,
                               row_publisher="Dilaksi")
        assert d.allowed is False
        assert d.state == tq.SESSION_BLANK
        assert d.publisher is None


def test_an_unregistered_account_is_refused(cfg):
    d = tq.authorise_click(cfg, session_email=STRANGER,
                           row_publisher="Dilaksi")
    assert d.allowed is False
    assert d.state == tq.SESSION_UNREGISTERED
    assert STRANGER in d.reason


def test_an_account_belonging_to_an_unapproved_publisher_is_refused(
        tmp_path):
    """Named in the config, address on file, approval absent."""
    cfg = dm_config(tmp_path, [
        approved("Muguntha", LEAD_MAIL),
        {"label": "Dilaksi", "session_emails": [DM_MAIL]}])
    d = tq.authorise_click(cfg, session_email=DM_MAIL,
                           row_publisher="Dilaksi")
    assert d.allowed is False
    assert d.state == tq.SESSION_UNAPPROVED
    assert d.publisher is not None and d.publisher.label == "Dilaksi"


def test_a_mismatched_authority_is_refused(cfg):
    """The actual hole this closes.

    Dilaksi is approved and her account is registered - and she may
    still not publish a row that says it goes out under Muguntha's
    authority. Picking either one of the two answers would be a
    fabrication about who sent the work.
    """
    d = tq.authorise_click(cfg, session_email=DM_MAIL,
                           row_publisher="Muguntha")
    assert d.allowed is False
    assert d.state == tq.SESSION_MISMATCHED
    assert "Dilaksi" in d.reason and "Muguntha" in d.reason


def test_a_row_naming_no_publisher_is_refused(cfg):
    d = tq.authorise_click(cfg, session_email=DM_MAIL, row_publisher="")
    assert d.allowed is False
    assert d.state == tq.SESSION_UNCONFIRMED


# -- and what is allowed -------------------------------------------------

def test_the_right_person_on_the_right_row_is_allowed(cfg):
    d = tq.authorise_click(cfg, session_email=DM_MAIL,
                           row_publisher="Dilaksi")
    assert d.allowed is True
    assert d.state == tq.SESSION_OK
    assert d.publisher.staff_id == 51
    assert "Account owner" in d.reason, "the reason names who approved"


def test_case_and_stray_whitespace_do_not_refuse_the_right_person(cfg):
    """Google reports the account with whatever case the person signed in
    with, and a sheet cell picks up a leading space. A refusal for a
    capital letter is the kind an operator fixes by turning the check
    off, which is worse than no check."""
    d = tq.authorise_click(cfg, session_email=f"  {DM_MAIL.upper()} ",
                           row_publisher="  dilaksi ")
    assert d.allowed is True, d.reason


def test_each_publisher_may_hold_more_than_one_account(tmp_path):
    cfg = dm_config(tmp_path, [
        {"label": "Dilaksi", "approved_by": "Account owner",
         "approved_at": "2026-12-03",
         "session_emails": [DM_MAIL, STRANGER]}])
    for mail in (DM_MAIL, STRANGER):
        assert tq.authorise_click(cfg, session_email=mail,
                                  row_publisher="Dilaksi").allowed is True


def test_the_audit_line_records_the_account_and_the_verdict(cfg):
    d = tq.authorise_click(cfg, session_email=DM_MAIL,
                           row_publisher="Dilaksi")
    event = d.audit_event(email=DM_MAIL, at="2026-12-03T10:00:00+05:30")
    assert event["event_type"] == "PUBLISH_CLICK_AUTHORISED"
    assert event["session_email"] == DM_MAIL
    assert event["actor_staff_id"] == 51
    assert event["session_state"] == tq.SESSION_OK

    refused = tq.authorise_click(cfg, session_email=STRANGER,
                                 row_publisher="Dilaksi")
    assert refused.audit_event(email=STRANGER, at="x")["event_type"] == \
        "PUBLISH_CLICK_DENIED"


def test_normalise_email_is_the_one_spelling_rule():
    assert tq.normalise_email("  A@B.C ") == "a@b.c"
    assert tq.normalise_email(None) == ""
    assert tq.normalise_email(0) == ""


# -- the worker wiring ---------------------------------------------------

WORKER = (ROOT / "automation" / "publish_request_worker.py").read_text(
    encoding="utf-8")


def test_the_worker_checks_the_click_before_it_writes_anything():
    """Order is the safety property.

    `_promote_if_ready` writes PENDING_SYNC to the Central Task Queue.
    If the session check ran after it, a click nobody could account for
    would still have changed a lead's tab. Structural, because the
    alternative is a live Sheets client.
    """
    click = WORKER.index("tq.authorise_click(")
    promote = WORKER.index("promoted = _promote_if_ready(")
    assert click < promote, (
        "authorise_click must run before the first sheet write")


def test_the_worker_refuses_rather_than_raising():
    """A refused click is a REJECTED request with a reason on the tab,
    not a traceback that leaves the request PROCESSING for ever."""
    assert "return pr.Outcome(pr.REJECTED, f\"{click.state}:" in WORKER


def test_every_request_tab_sheets_call_is_retried():
    """The worker's own 429 handling.

    `open_by_key`, `worksheet`, `get_all_values` and `batch_update` all
    spend read or write quota and all 429. They sat unretried: a
    quota-exhausted minute meant a worker that would not start, or a
    claimed request it could not write an outcome for. The heartbeat is
    deliberately NOT in this list - it already returns False and tries
    again next pass, and making it wait 62 seconds would stall the pass
    it is only reporting on.
    """
    import re
    body = WORKER[WORKER.index("class RequestTab"):
                  WORKER.index("def _promote_if_ready")]
    for call in ("open_by_key", "self._book.worksheet",
                 "self.ws.get_all_values", "self.ws.batch_update"):
        for line in body.splitlines():
            if call in line and not line.lstrip().startswith("#"):
                assert "retry(" in line, (
                    f"{call} is called outside retry: {line.strip()}")


# -- the live overlay on this PC -----------------------------------------

@pytest.mark.skipif(not pp.DM.overlay_path.is_file(),
                    reason="no standing DM approval on this machine")
def test_the_standing_approval_on_this_pc_is_usable_by_both_publishers():
    """A check on the operator file, asserted without reading an address
    out loud: deleting it is the documented way to withdraw publishing,
    so this test failing is information, not a broken test."""
    live = tq.load_pilot_config(path=pp.DM.config_file,
                                overlay=pp.DM.overlay_path)
    by_label = {p.label: p for p in live.publishers}
    for label in ("Muguntha", "Dilaksi"):
        p = by_label[label]
        assert p.authorised, f"{label} is not approved on this PC"
        assert p.session_emails, (
            f"{label} is approved but has no Google account registered, "
            f"so the Publish button will refuse them")
    # Named, identity resolved, still not approved: publishing rights
    # are a separate grant and nobody has made it for these two.
    assert not by_label["Sathees"].authorised
    assert not by_label["MD"].authorised
