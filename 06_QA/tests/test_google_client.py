"""One way to reach the credential helper, for every caller.

The bug this closes was found in production. `automation` is not on
sys.path, so `import google_credentials` works only if something else
has already walked the tree IN THE SAME PROCESS. `ph_sheet` did the
walk; `sheet_writer` and `publish_enroll` did not. A serverless instance
that had rendered a workspace page could save a task; a cold one
handling only the POST reported

    the write failed: ModuleNotFoundError: No module named
    'google_credentials'

for a task that was perfectly valid.
"""

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from department_eod import google_client          # noqa: E402
from department_eod import ph_sheet               # noqa: E402
from department_eod import publish_enroll         # noqa: E402
from department_eod import sheet_writer           # noqa: E402


def test_the_helper_directory_is_found_by_walking_up():
    found = google_client.helper_dir()
    assert found is not None
    assert (found / "google_credentials.py").is_file()
    assert found.name == "automation"


def test_an_injected_client_is_passed_straight_back():
    """Every caller accepts an injected client, which is how the tests
    never reach Google."""
    sentinel = object()
    assert google_client.authorize(sentinel) is sentinel


def test_a_missing_helper_raises_rather_than_importing_nothing(monkeypatch):
    monkeypatch.setattr(google_client, "helper_dir", lambda: None)
    with pytest.raises(google_client.NotAvailable) as exc:
        google_client.authorize()
    assert "no Google credential can be resolved" in str(exc.value)
    assert "Nothing was read or written" in str(exc.value)


def test_a_rejected_credential_does_not_echo_it(monkeypatch):
    """The type tells a missing credential from a rejected one, and that
    is all it should take."""
    class Helper:
        @staticmethod
        def credential_path():
            return "/secret/path/key.json"

        @staticmethod
        def authorize(path):
            raise ValueError(f"bad key at {path} token=ya29.SECRETVALUE")
    monkeypatch.setattr(google_client, "_import_helper", lambda: Helper())
    with pytest.raises(google_client.NotAvailable) as exc:
        google_client.authorize()
    said = str(exc.value)
    assert "ya29.SECRETVALUE" not in said
    assert "/secret/path/key.json" not in said
    assert "ValueError" in said


def test_credential_path_falls_back_to_the_environment(monkeypatch):
    monkeypatch.setattr(google_client, "helper_dir", lambda: None)
    monkeypatch.setenv("EOD_GSHEETS_CRED_FILE", "C:/keys/k.json")
    assert google_client.credential_path() == "C:/keys/k.json"


# --- the thing that actually regressed --------------------------------------

@pytest.mark.parametrize("module", [sheet_writer, publish_enroll, ph_sheet])
def test_no_caller_does_a_bare_import_of_the_helper(module):
    """A bare `import google_credentials` is the bug. It must appear in
    exactly one place - `google_client`, which does the walk first."""
    src = pathlib.Path(module.__file__).read_text(encoding="utf-8")
    code = "\n".join(line for line in src.splitlines()
                     if not line.lstrip().startswith("#"))
    assert "import google_credentials" not in code, (
        f"{module.__name__} imports the helper directly; it must go "
        f"through google_client, which puts automation on sys.path")


@pytest.mark.parametrize("module", [sheet_writer, publish_enroll, ph_sheet])
def test_every_caller_goes_through_the_one_helper(module):
    src = pathlib.Path(module.__file__).read_text(encoding="utf-8")
    assert "google_client.authorize" in src


def test_the_walk_exists_in_exactly_one_module():
    """Two copies of the walk is how two call sites come to disagree."""
    build = ROOT / "04_Build"
    # The marker is the helper's own filename: a module that names it is
    # a module that locates it for itself.
    walkers = sorted(
        p.name for p in build.rglob("*.py")
        if '"google_credentials.py"' in p.read_text(encoding="utf-8"))
    assert walkers == ["google_client.py"], (
        f"the walk should live in google_client alone, found in {walkers}")
