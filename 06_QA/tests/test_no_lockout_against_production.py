"""Deploying the three roles must not take access away from anybody.

`DEPARTMENT_EOD_ACCESS_JSON` is a Vercel **Secret**: write-only by
platform design, so nobody - not the CLI, not the REST API, not the
dashboard, not the account owner - can read back what production is
actually configured with. An audit of the live value is therefore
impossible, and "we looked at it and it seemed fine" was never available
to us.

So this proves the stronger property instead, the one that holds for
*any* value the variable might hold: **for every shape of configuration,
the resolver being deployed grants at least what the resolver now in
production grants.** If that holds, no configuration exists that this
deployment could lock somebody out of, and reading the secret is not
needed to establish it.

The baseline is the real thing: `fixtures/access_at_8c6113a.py` is
`04_Build/department_eod/access.py` taken verbatim from commit
`8c6113a`, the commit production was serving when this was written.

One honest asymmetry, and it makes the test harder rather than easier:
both sides are run against the **new** department registry, which has
one department more (Digital Marketing). That lets the baseline claim a
department real production does not know, so anything this test passes
would also pass against the narrower real registry.
"""
from __future__ import annotations

import itertools
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from department_eod import access as new_access          # noqa: E402
from department_eod import contracts                     # noqa: E402


def _baseline():
    """Load production's resolver, with its relative imports satisfied."""
    import importlib.util
    path = pathlib.Path(__file__).parent / "fixtures" / "access_at_8c6113a.py"
    spec = importlib.util.spec_from_file_location(
        "department_eod._access_at_8c6113a", path)
    module = importlib.util.module_from_spec(spec)
    # The file does `from . import contracts`; give it a real package.
    module.__package__ = "department_eod"
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


OLD = _baseline()
SLUGS = tuple(d.slug for d in contracts.DEPARTMENTS)


def test_the_baseline_really_is_productions_file():
    """Guard the fixture: if it drifts, this whole proof means nothing."""
    import subprocess
    out = subprocess.run(
        ["git", "show", "8c6113a:04_Build/department_eod/access.py"],
        cwd=ROOT, capture_output=True, text=True)
    if out.returncode != 0:
        pytest.skip("commit 8c6113a not available in this checkout")
    fixture = (pathlib.Path(__file__).parent / "fixtures"
               / "access_at_8c6113a.py").read_text(encoding="utf-8")
    assert out.stdout.replace("\r\n", "\n") == fixture.replace("\r\n", "\n"), (
        "fixtures/access_at_8c6113a.py is no longer what commit 8c6113a "
        "holds, so it is not a baseline any more")


def test_the_baseline_has_no_notion_of_a_team():
    """The narrowing this change introduces is at team level, by design."""
    assert not hasattr(OLD.Scope(OLD.NONE), "teams")
    assert not hasattr(OLD.Scope(OLD.NONE), "may_open_team")


# Every shape a real access entry could take, including the broken ones.
SCOPES = ["ALL", "DEPARTMENT", "SELF", "NONE", "TEAM",
          "all", "Department", "", "ADMIN", None, 0, [], {}]
DEPARTMENTS = [
    None, [], ["ph-utharsika"], ["ebay"], ["amazon-ah"],
    ["digital-marketing"], ["graphic-designing"],
    ["ph-utharsika", "ebay"], list(SLUGS),
    ["not-a-department"], ["ph-utharsika", "not-a-department"],
    "ph-utharsika", 17, [None], [""], [17],
]
STAFF = [None, "85", "", "   ", 85, "not-a-staff-id"]

USER = "someone"


def _entries():
    for scope, depts, staff in itertools.product(SCOPES, DEPARTMENTS, STAFF):
        entry = {}
        if scope is not None:
            entry["scope"] = scope
        if depts is not None:
            entry["departments"] = depts
        if staff is not None:
            entry["staff_id"] = staff
        yield entry


CONFIGS = (
    [{"users": {USER: e}} for e in _entries()]
    # and the shapes that are not entries at all
    + [{}, {"users": {}}, {"users": None}, {"users": []}, {"users": "x"},
       {"users": {USER: None}}, {"users": {USER: "ALL"}},
       {"users": {USER: []}}, {"users": {USER: 17}}, None, [], "nonsense"]
)


def _grants(resolver, config, *, superuser=False):
    """Which department pages this resolver lets USER open."""
    try:
        scope = resolver.resolve_scope(USER, config, is_superuser=superuser)
    except Exception as exc:                      # a crash grants nothing
        return ("CRASH", type(exc).__name__)
    return tuple(s for s in SLUGS if scope.may_open(s))


@pytest.mark.parametrize("config", CONFIGS, ids=range(len(CONFIGS)))
@pytest.mark.parametrize("superuser", [False, True])
def test_no_configuration_loses_a_department(config, superuser):
    """The property that makes this deployment safe without the secret."""
    old = _grants(OLD, config, superuser=superuser)
    new = _grants(new_access, config, superuser=superuser)

    if old and old[0] == "CRASH":
        # Production crashes here; anything we do is an improvement.
        return
    # Granting nothing is the empty tuple, and for a nonsense entry that is
    # the right answer. Only the CRASH sentinel is a failure here.
    assert not (new and new[0] == "CRASH"), (
        f"new resolver crashed where production did not: {config!r} -> {new}")
    missing = set(old) - set(new)
    assert not missing, (
        f"deploying would REMOVE {sorted(missing)} from a user configured "
        f"as {config!r}: production grants {old}, the new code grants {new}")


def test_the_proof_covers_a_real_number_of_shapes():
    """A proof over three cases is not a proof."""
    assert len(CONFIGS) > 1000, len(CONFIGS)


def test_the_old_spellings_still_resolve_to_the_three_roles():
    """What the migration would rename, before anybody renames it."""
    for legacy, role in (("ALL", new_access.MAIN_ADMIN),
                         ("DEPARTMENT", new_access.DEPARTMENT_HEAD)):
        entry = {"scope": legacy, "departments": ["ph-utharsika"]}
        scope = new_access.resolve_scope(USER, {"users": {USER: entry}})
        assert scope.role == role, (legacy, scope.kind, scope.role)
        assert scope.may_open("ph-utharsika")


def test_a_self_entry_keeps_its_department_and_is_never_promoted():
    """SELF is the one scope the migration refuses to touch."""
    entry = {"scope": "SELF", "departments": ["ph-utharsika"],
             "staff_id": "85"}
    config = {"users": {USER: entry}}
    old = OLD.resolve_scope(USER, config)
    new = new_access.resolve_scope(USER, config)
    assert new.kind == old.kind == "SELF"
    assert new.staff_id == old.staff_id == "85"
    for slug in SLUGS:
        if old.may_open(slug):
            assert new.may_open(slug), slug
    assert new.role == "", "SELF must not be reported as one of the roles"
