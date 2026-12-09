"""Deployment provenance: which commit is live, or an honest unknown.

Phase 0's first finding was that a CLI deploy to Vercel records no Git ref,
so nothing could answer "which commit is running". The brief says plainly not
to assume the reported deployed commit still matches the deployment.

The trap these tests guard is the tempting fix: if no stamp is present, read
the checkout's HEAD. That reports the commit of whoever is *looking* rather
than the one that was *deployed*, and it reads as authoritative. It is worse
than saying nothing, so it must stay impossible.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import build_stamp  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SHA = "b27610570bff0c88fb64e9240904e0c8257ae06d"


def write(tmp_path, **over):
    payload = {"commit": SHA, "short": SHA[:7], "branch": "main",
               "subject": "a change", "stamped_at": "2026-12-09T06:00:00Z",
               "clean": True, "uncommitted_files": 0}
    payload.update(over)
    path = tmp_path / "build_stamp.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


# --- the trap ----------------------------------------------------------------

def test_a_missing_stamp_is_unknown_not_the_local_head(tmp_path):
    out = build_stamp.load(tmp_path / "absent.json")
    assert out.state == build_stamp.UNKNOWN
    assert out.commit == ""
    assert out.short == ""


def test_the_reader_never_shells_out_to_git():
    """Reading git here would answer with the reader's own checkout."""
    text = Path(build_stamp.__file__).read_text(encoding="utf-8")
    for forbidden in ("subprocess", "rev-parse", "import git"):
        assert forbidden not in text, (
            f"{forbidden!r} in the reader would report the commit of whoever "
            f"is looking, not the deployed one")


def test_an_unknown_stamp_explains_why_and_names_the_fix(tmp_path):
    note = build_stamp.load(tmp_path / "absent.json").note
    assert "stamp_build.py" in note
    assert "not the one that was deployed" in note


def test_an_unknown_stamp_is_not_styled_as_healthy(tmp_path):
    assert build_stamp.load(tmp_path / "absent.json").pill == "pill-muted"


# --- a dirty build is reported as dirty --------------------------------------

def test_a_clean_build_is_clean(tmp_path):
    out = build_stamp.load(write(tmp_path))
    assert out.state == build_stamp.CLEAN
    assert out.note == ""
    assert out.pill == "pill-ok"


def test_a_dirty_build_says_it_cannot_be_reproduced(tmp_path):
    """This is the whole value of the stamp: a deployment built from
    uncommitted edits is not recoverable from its commit."""
    out = build_stamp.load(write(tmp_path, clean=False, uncommitted_files=3))
    assert out.state == build_stamp.DIRTY
    assert "cannot be reproduced" in out.note
    assert "3" in out.note


def test_a_dirty_build_warns_that_rollback_is_not_exact(tmp_path):
    out = build_stamp.load(write(tmp_path, clean=False, uncommitted_files=1))
    assert "will not give you exactly what is running" in out.note


def test_a_dirty_build_is_not_shown_as_ok(tmp_path):
    assert build_stamp.load(
        write(tmp_path, clean=False)).pill != "pill-ok"


def test_a_missing_clean_flag_is_treated_as_dirty(tmp_path):
    """Absent information is not health, here as everywhere else."""
    path = tmp_path / "build_stamp.json"
    path.write_text(json.dumps({"commit": SHA, "short": SHA[:7]}),
                    encoding="utf-8")
    assert build_stamp.load(path).state == build_stamp.DIRTY


# --- robustness --------------------------------------------------------------

def test_a_broken_stamp_is_unknown_not_a_crash(tmp_path):
    path = tmp_path / "build_stamp.json"
    path.write_text("{not json", encoding="utf-8")
    assert build_stamp.load(path).state == build_stamp.UNKNOWN


@pytest.mark.parametrize("payload", ['{}', '[]', '{"commit": ""}', 'null'])
def test_a_stamp_with_no_commit_claims_nothing(tmp_path, payload):
    path = tmp_path / "build_stamp.json"
    path.write_text(payload, encoding="utf-8")
    out = build_stamp.load(path)
    assert out.state == build_stamp.UNKNOWN
    assert not out.known


def test_the_env_override_is_honoured(tmp_path, monkeypatch):
    path = write(tmp_path)
    monkeypatch.setenv("DEPARTMENT_EOD_BUILD_STAMP", str(path))
    assert build_stamp.load().commit == SHA


def test_a_long_commit_is_shortened_for_display(tmp_path):
    out = build_stamp.load(write(tmp_path, short=SHA))
    assert len(out.short) <= 12


# --- the stamp must reach the bundle, and must not reach a commit -----------

def test_the_stamp_is_git_ignored():
    """It describes one upload, not the source. CLAUDE.md forbids committing
    snapshots, and this is one."""
    text = (REPO / ".gitignore").read_text(encoding="utf-8")
    assert "build_stamp.json" in text


def test_the_stamp_is_NOT_vercel_ignored():
    """The opposite of the line above, and easy to get wrong: excluding it
    from the bundle would leave the deployed page unable to say what it is.

    `.vercelignore` governs CLI uploads and `.gitignore` does not, which is
    exactly why these two have to be checked separately - the same filename
    has to be in one and absent from the other.
    """
    path = REPO / ".vercelignore"
    if not path.is_file():
        pytest.skip("no .vercelignore in this checkout")
    for line in path.read_text(encoding="utf-8").splitlines():
        bare = line.strip()
        if bare.startswith("#") or not bare:
            continue
        assert "build_stamp" not in bare, (
            f"{bare!r} would keep the stamp out of the deployed bundle")


def test_the_writer_refuses_to_invent_provenance(monkeypatch, tmp_path):
    """No git, no stamp: a file claiming a commit it did not read would be
    worse than none.

    Checked by running the writer with git silenced, not by grepping its
    source - the first version of this test looked for a message that is
    split across two lines and so is not contiguous in the file.
    """
    sys.path.insert(0, str(REPO / "automation"))
    import stamp_build

    monkeypatch.setattr(stamp_build, "git", lambda *a: "")
    monkeypatch.setattr(stamp_build, "TARGET", tmp_path / "build_stamp.json")
    assert stamp_build.main([]) == 2
    assert not (tmp_path / "build_stamp.json").exists(), (
        "it wrote a stamp with no commit in it")


def test_the_writer_records_a_dirty_tree(monkeypatch, tmp_path):
    """The flag that makes the stamp worth having."""
    sys.path.insert(0, str(REPO / "automation"))
    import stamp_build

    monkeypatch.setattr(stamp_build, "git",
                        lambda *a: (" M one.py" if a[0] == "status" else SHA))
    monkeypatch.setattr(stamp_build, "TARGET", tmp_path / "build_stamp.json")
    assert stamp_build.main([]) == 0
    written = json.loads((tmp_path / "build_stamp.json").read_text())
    assert written["clean"] is False
    assert written["uncommitted_files"] == 1
    assert build_stamp.load(tmp_path / "build_stamp.json").state ==         build_stamp.DIRTY
