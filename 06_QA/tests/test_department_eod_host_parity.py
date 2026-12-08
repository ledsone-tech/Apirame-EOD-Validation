"""`django_host/` is a copy of the host's code, so it can go stale.

`test_department_eod_views.py` tests this module against copies of
`apps/dashboard/access.py` and `apps/dashboard/views.py` taken from
`digitweb-eod` branch `prod`. If the host changes its authorization and the
copy does not, those tests keep passing while telling you nothing - the worst
failure mode a test harness has.

So when a `digitweb-eod` checkout is present, the copies are compared against
it here. Comparison is on the parsed code with docstrings removed, because
the copies carry their own provenance docstrings and a wording change is not
a behaviour change.

Where no checkout is present the tests **skip with a reason**. A skip is not
a pass: it says the parity was not checked on this machine, which is the
honest answer on a PC that has only this repository.
"""

import ast
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
COPIES = TESTS / "django_host" / "apps" / "dashboard"

#: Where a digitweb-eod checkout is looked for, in order.
CANDIDATES = (
    Path.home() / "eod-dev" / "prod-wt",
    Path.home() / "eod-dev" / "digitweb-eod",
)


def host_root():
    for candidate in CANDIDATES:
        if (candidate / "apps" / "dashboard" / "access.py").is_file():
            return candidate
    return None


def strip_docstrings(tree):
    """Remove every docstring, so wording cannot fail a behaviour check."""
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.FunctionDef,
                                 ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        body = node.body
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            node.body = body[1:]
    return tree


def code_of(path, name=None):
    tree = strip_docstrings(ast.parse(path.read_text(encoding="utf-8")))
    if name is None:
        return ast.dump(tree)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.dump(node)
    raise AssertionError(f"{path} defines no function named {name!r}")


@pytest.fixture(scope="module")
def host():
    root = host_root()
    if root is None:
        pytest.skip(
            "no digitweb-eod checkout found at "
            + " or ".join(str(c) for c in CANDIDATES)
            + " - the host-code copies in django_host/ were NOT checked for "
              "drift on this machine")
    return root


def test_the_copied_signed_in_still_matches_the_host(host):
    theirs = code_of(host / "apps" / "dashboard" / "access.py", "signed_in")
    ours = code_of(COPIES / "access.py", "signed_in")

    assert ours == theirs, (
        "apps/dashboard/access.py:signed_in has changed in digitweb-eod. "
        "Update django_host/apps/dashboard/access.py to match, then re-read "
        "test_department_eod_views.py: the module's own behaviour may need "
        "to change too.")


def test_the_copied_login_url_still_matches_the_host(host):
    def login_url(path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                    getattr(t, "id", "") == "LOGIN_URL" for t in node.targets):
                return node.value.value
        raise AssertionError(f"{path} sets no LOGIN_URL")

    assert login_url(COPIES / "access.py") == \
        login_url(host / "apps" / "dashboard" / "access.py")


def test_the_copied_page_context_still_matches_the_host(host):
    theirs = code_of(host / "apps" / "dashboard" / "views.py", "page_context")
    ours = code_of(COPIES / "views.py", "page_context")

    assert ours == theirs, (
        "apps/dashboard/views.py:page_context has changed in digitweb-eod. "
        "Update django_host/apps/dashboard/views.py to match.")


def test_the_host_still_extends_the_base_template_this_module_extends(host):
    """The module's templates say `{% extends "dashboard/base.html" %}`."""
    base = host / "apps" / "dashboard" / "templates" / "dashboard" / "base.html"

    assert base.is_file(), (
        "digitweb-eod no longer has dashboard/base.html; every template in "
        "department_eod extends it")


@pytest.mark.parametrize("block", ["title", "breadcrumbs", "content"])
def test_the_hosts_base_template_still_offers_the_blocks_used(host, block):
    base = (host / "apps" / "dashboard" / "templates" / "dashboard"
            / "base.html").read_text(encoding="utf-8")

    assert "{% block " + block + " %}" in base, (
        f"the host's base.html no longer defines a '{block}' block, which "
        f"department_eod's templates fill")


@pytest.mark.parametrize("css_class", [
    "table.data", ".pill", ".pill-off", ".card", ".lede", ".crumbs",
    ".filters", ".button", ".button-secondary", ".empty",
])
def test_every_host_css_class_the_templates_rely_on_still_exists(host,
                                                                 css_class):
    """This module ships no CSS: it borrows the host's. So it can be removed.

    A missing class is not a crash, which is exactly why it needs a test -
    the page would render unstyled and nobody would get an error.
    """
    css = (host / "apps" / "dashboard" / "static" / "dashboard"
           / "app.css").read_text(encoding="utf-8")

    assert css_class in css, (
        f"the host's app.css no longer defines {css_class}, which "
        f"department_eod's templates use")


def test_the_module_ships_no_css_of_its_own():
    """If this ever fails, the test above has stopped being the safeguard."""
    pkg = TESTS.parents[1] / "04_Build" / "department_eod"

    assert list(pkg.rglob("*.css")) == []
