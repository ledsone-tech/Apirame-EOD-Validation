"""`sheet_writer.safe_error`: a failure must be diagnosable.

The write handler used to report only the exception's class, which is
safe and useless - "ModuleNotFoundError" does not say which module, so a
real production failure could not be acted on. These tests hold the
message in and the credentials out.
"""

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from department_eod import sheet_writer     # noqa: E402

# --- a failure must be diagnosable without leaking a credential -------------

def test_safe_error_keeps_the_message_not_only_the_class():
    """The class alone was all this reported, which is safe and useless:
    'ModuleNotFoundError' does not say which module."""
    got = sheet_writer.safe_error(
        ModuleNotFoundError("No module named 'psycopg'"))
    assert got == "ModuleNotFoundError: No module named 'psycopg'"


@pytest.mark.parametrize("secret", [
    "postgres://user:pw@host:5432/db",
    "postgresql://user:pw@host/db",
    "ya29.AbCdEfGhIjKlMnOpQrStUv",
    "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz",
    "1//0abcdefghijklmnop",
    "svc-account@my-project.iam.gserviceaccount.com",
    "password=hunter2",
    "api_key: abcdef123456",
    "token=shhh-do-not-print",
])
def test_a_credential_shaped_value_is_masked(secret):
    """Masked by VALUE, not by key. An exception message does not label
    its parts, so a key-based filter would sail past a bare token."""
    got = sheet_writer.safe_error(RuntimeError(f"failed using {secret} ok"))
    assert secret not in got
    assert "[redacted]" in got


def test_a_private_key_block_is_masked():
    pem = ("-----BEGIN PRIVATE KEY-----\nAAAABBBBCCCC\n"
           "-----END PRIVATE KEY-----")
    got = sheet_writer.safe_error(RuntimeError(f"bad key {pem}"))
    assert "AAAABBBBCCCC" not in got
    assert "[redacted]" in got


def test_an_empty_message_falls_back_to_the_class():
    assert sheet_writer.safe_error(ValueError("")) == "ValueError"


def test_a_long_message_is_truncated():
    got = sheet_writer.safe_error(RuntimeError("x" * 900))
    assert len(got) < 400
    assert got.endswith("...")


def test_the_write_handler_uses_safe_error_not_the_bare_class():
    """The wiring, asserted at the one line that reports a failed write.

    Checked by source rather than by driving `append_task`, which
    refuses a row on validation long before it reaches the write - so a
    behavioural test here would pass without ever touching the handler.
    The behaviour itself is covered by the formatter tests above, and
    was observed in production: the deployed page reported
    "the write failed: ModuleNotFoundError" from exactly this line.
    """
    src = pathlib.Path(sheet_writer.__file__).read_text(encoding="utf-8")
    assert "the write failed: {safe_error(exc)}" in src
    assert "the write failed: {type(exc).__name__}" not in src
