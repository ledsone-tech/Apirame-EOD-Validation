"""Read-only Firestore access for the Amazon Team (AH) EOD source.

Task A. This module is the ONLY sanctioned way the AH automation reaches
Firestore, and it accepts **no password**. There is deliberately no
email/password code path here: the 2026-12-07 investigation used a person's
login, which is acceptable for a one-off authorised read and unacceptable for
anything scheduled, because the job would act with that employee's full admin
rights and would break the moment the password changed.

Credential resolution, in order. The first that exists is used:

  1. ``$AH_FIRESTORE_CRED_FILE``                 - explicit override
  2. ``~/.eod_secrets/ah_firestore_reader.json`` - the expected location
  3. Application Default Credentials             - ``$GOOGLE_APPLICATION_CREDENTIALS``
                                                   or the gcloud ADC file

If none exists the module raises ``CredentialMissing``, whose message is the
exact IAM action the Firebase project administrator must perform. It never
falls back to anything weaker and never prompts.

Least privilege: the only role required is **roles/datastore.viewer** and the
only OAuth scope requested is ``auth/datastore``. That scope cannot write, and
it reaches no other Google product - not Drive, not Sheets, not Storage, not
Firebase Auth.

Read-only by construction: ``_get`` is the single HTTP primitive and it issues
``GET``. There is no POST, PATCH, DELETE, :commit, :batchWrite or :runQuery
call in this file.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ah_sheets                                              # noqa: E402

#: Read from the git-ignored config: the id embeds a staff member's
#: name, which CLAUDE.md forbids committing.
PROJECT = ah_sheets.firestore_project()
COLLECTION = "eod_tasks"
SCOPES = ["https://www.googleapis.com/auth/datastore"]
ROLE = "roles/datastore.viewer"
BASE = (f"https://firestore.googleapis.com/v1/projects/{PROJECT}"
        f"/databases/(default)/documents")
SL = timezone(timedelta(hours=5, minutes=30))

EXPECTED_KEY = Path.home() / ".eod_secrets" / "ah_firestore_reader.json"

IAM_SETUP = f"""\
No read-only Firestore credential is available, so the AH automation cannot
run. This is BLOCKER B-13 and it needs the administrator of Firebase project
'{PROJECT}'. Exact actions:

  1. Create a service account in project {PROJECT}, for example
         ah-eod-reader@{PROJECT}.iam.gserviceaccount.com
  2. Grant it exactly ONE role, project-scoped:
         {ROLE}            (Cloud Datastore Viewer - Firestore read, no write)
     Do NOT grant Owner, Editor, datastore.user or firebase.admin. Viewer on
     Datastore is sufficient for every read this automation performs.
  3. Create a JSON key for it and place the file at
         {EXPECTED_KEY}
     outside every repository. Do not paste it into chat, a sheet, a log or
     an evidence file.
  4. Confirm the Firestore security rules do not have to change: a service
     account authenticates through IAM and bypasses security rules, so no rule
     edit is needed and none should be made for this.

Equivalent gcloud, run by the administrator:

  gcloud iam service-accounts create ah-eod-reader --project {PROJECT}
  gcloud projects add-iam-policy-binding {PROJECT} \\
      --member serviceAccount:ah-eod-reader@{PROJECT}.iam.gserviceaccount.com \\
      --role {ROLE}
  gcloud iam service-accounts keys create "{EXPECTED_KEY}" \\
      --iam-account ah-eod-reader@{PROJECT}.iam.gserviceaccount.com

Until that file exists this automation stays disabled. A personal login is not
an acceptable substitute and this module will not accept one.\
"""


class CredentialMissing(RuntimeError):
    """No service account and no ADC. Carries the IAM setup instruction."""


class FirestoreReadError(RuntimeError):
    pass


# ---------------------------------------------------------------- credentials

def credential_state() -> dict:
    """What credential is available, WITHOUT loading or printing any secret."""
    override = os.environ.get("AH_FIRESTORE_CRED_FILE") or ""
    adc_env = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or ""
    gcloud_adc = (Path(os.environ.get("APPDATA", Path.home()))
                  / "gcloud" / "application_default_credentials.json")
    return {
        "override_env_set": bool(override),
        "override_exists": bool(override) and Path(override).is_file(),
        "expected_key_path": str(EXPECTED_KEY),
        "expected_key_exists": EXPECTED_KEY.is_file(),
        "adc_env_set": bool(adc_env),
        "adc_env_exists": bool(adc_env) and Path(adc_env).is_file(),
        "gcloud_adc_exists": gcloud_adc.is_file(),
        "role_required": ROLE,
        "scopes_requested": SCOPES,
        "accepts_password": False,
    }


def available() -> bool:
    st = credential_state()
    return bool(st["override_exists"] or st["expected_key_exists"]
                or st["adc_env_exists"] or st["gcloud_adc_exists"])


def _token() -> str:
    """An access token from a service account key or from ADC. No password."""
    st = credential_state()
    key = None
    if st["override_exists"]:
        key = Path(os.environ["AH_FIRESTORE_CRED_FILE"])
    elif st["expected_key_exists"]:
        key = EXPECTED_KEY

    try:
        if key is not None:
            from google.oauth2 import service_account
            payload = json.loads(key.read_text(encoding="utf-8"))
            if payload.get("type") != "service_account":
                raise CredentialMissing(
                    f"{key} is not a service-account key (its \"type\" is "
                    f"{payload.get('type')!r}). The public Firebase web config "
                    f"(apiKey/authDomain/projectId) is NOT a credential and "
                    f"cannot be used here.\n\n{IAM_SETUP}")
            creds = service_account.Credentials.from_service_account_file(
                str(key), scopes=SCOPES)
        elif st["adc_env_exists"] or st["gcloud_adc_exists"]:
            import google.auth
            creds, _ = google.auth.default(scopes=SCOPES)
        else:
            raise CredentialMissing(IAM_SETUP)
    except ImportError as exc:                       # pragma: no cover
        raise FirestoreReadError(
            f"google-auth is not importable ({exc}); it ships with gspread, "
            f"so run this with the interpreter that has gspread installed.")

    from google.auth.transport.requests import Request
    creds.refresh(Request())
    return creds.token


# ----------------------------------------------------------------- reads only

def _get(url: str, token: str) -> dict:
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {token}"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:400]
        if exc.code in (401, 403):
            raise FirestoreReadError(
                f"Firestore refused the read: HTTP {exc.code}. The credential "
                f"exists but is not authorised. Confirm the service account "
                f"holds {ROLE} on project {PROJECT}.\n{body}")
        raise FirestoreReadError(f"HTTP {exc.code} from Firestore\n{body}")


def untype(v):
    if not isinstance(v, dict):
        return v
    for k, conv in (("stringValue", str), ("integerValue", int),
                    ("doubleValue", float), ("booleanValue", bool),
                    ("timestampValue", str), ("referenceValue", str)):
        if k in v:
            return conv(v[k])
    if "nullValue" in v:
        return None
    if "arrayValue" in v:
        return [untype(x) for x in v["arrayValue"].get("values", [])]
    if "mapValue" in v:
        return {k: untype(x)
                for k, x in v["mapValue"].get("fields", {}).items()}
    return v


def capture(skip_images: bool = True) -> dict:
    """Every document of the collection, flattened. GET only."""
    token = _token()
    docs, page = {}, ""
    while True:
        url = f"{BASE}/{COLLECTION}?pageSize=300"
        if page:
            url += "&pageToken=" + urllib.parse.quote(page)
        res = _get(url, token)
        for d in res.get("documents", []):
            name = d["name"].rsplit("/", 1)[-1]
            if skip_images and name.startswith("img_"):
                docs[name] = {"_name": name, "_skipped": "image blob"}
                continue
            docs[name] = {
                "_name": name,
                "_updateTime": d.get("updateTime"),
                "_createTime": d.get("createTime"),
                **{k: untype(v) for k, v in (d.get("fields") or {}).items()},
            }
        page = res.get("nextPageToken", "")
        if not page:
            break
    return {
        "_source": {
            "application": "Amazon Team EOD Review System",
            "store": f"Firestore {PROJECT} / {COLLECTION}",
            "read_api": "Firestore REST API v1, GET only",
            "auth": "service account / ADC, scope auth/datastore, "
                    "role roles/datastore.viewer. NO PASSWORD.",
            "captured_at": datetime.now(SL).isoformat(timespec="seconds"),
            "document_count": len(docs),
        },
        "documents": docs,
    }


def verify() -> dict:
    """Task A.5 - prove read access with the least-privilege credential."""
    token = _token()
    probe = _get(f"{BASE}/{COLLECTION}?pageSize=1&mask.fieldPaths=date", token)
    return {"ok": True, "documents_returned": len(probe.get("documents", [])),
            "collection": COLLECTION, "project": PROJECT,
            "scopes": SCOPES, "role_required": ROLE}


if __name__ == "__main__":
    state = credential_state()
    print(json.dumps(state, indent=1))
    if not available():
        print("\n" + IAM_SETUP)
        raise SystemExit(3)
    print("\n" + json.dumps(verify(), indent=1))
