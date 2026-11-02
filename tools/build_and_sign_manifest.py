#!/usr/bin/env python3
"""
===============================================================================
 build_and_sign_manifest.py: sign the tip catalog
===============================================================================

 WHAT THIS DOES
 Writes content/index.json: every content file with its SHA-256, a version
 number one higher than the last, a timestamp, and an Ed25519 signature over
 the whole list. The app verifies that signature against the public key
 compiled into it before reading any file, so a catalog that was altered in
 transit or on the CDN is refused. Signing works like a wax seal: the private
 key is the stamp, the public key is the pattern anyone can check.

 The manifest has this shape:

     {
       "contentVersion": 42,
       "generatedAt": "2026-07-22T09:00:00Z",
       "files": [ { "path": "apps/meta/...json", "sha256": "3b1f..." } ],
       "signature": "ed25519:..."
     }

 The app's ContentVerifier reads exactly these keys, in this shape; adding a
 key here breaks verification on every phone.

 WHO RUNS IT
 GitHub Actions (release-content.yml), whenever content changes on main. Run
 it by hand only while testing.

 SETUP
 The signing key is read from the environment, never from a file:

     export UNTRACK_SIGNING_KEY=<base64 private key from generate_keys.py>
     python tools/build_and_sign_manifest.py

 EXIT CODES
   0 = manifest written
   2 = could not run (missing dependency or signing key)
===============================================================================
"""

import base64
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    print("Missing dependency. Run: pip install -r tools/requirements.txt")
    sys.exit(2)


REPO_ROOT = Path(__file__).resolve().parents[1]
CONTENT_DIR = REPO_ROOT / "content"
MANIFEST_PATH = CONTENT_DIR / "index.json"


def find_content_files():
    """Every content file, in a stable order so the manifest is reproducible."""
    paths = []
    for group in ("apps", "device"):
        group_dir = CONTENT_DIR / group
        if group_dir.is_dir():
            paths += sorted(group_dir.rglob("*.json"))
    return paths


def fingerprint(path):
    """SHA-256 of a file's bytes, as hex."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bytes_to_sign(manifest):
    """The exact bytes that get signed and later verified.

    Must match verify_manifest.py, the app's ContentVerifier.canonicalBytes and
    the app repository's tools/content_source.py byte for byte:

      - the "signature" field is dropped
      - keys are sorted
      - no whitespace between items
      - UTF-8

    The order of the "files" list is preserved.
    """
    unsigned = {key: value for key, value in manifest.items() if key != "signature"}
    return json.dumps(
        unsigned,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


class MalformedManifest(RuntimeError):
    """The existing manifest could not be read. Refuse rather than guess."""


def read_previous_version():
    """The last contentVersion, to be incremented.

    The app accepts only a version strictly higher than the one it has, so the
    counter only goes up. An absent manifest means nothing has been published
    and 0 is correct. An unreadable one is fatal: restarting the counter at 1
    would be a catalog every phone refuses.
    """
    if not MANIFEST_PATH.exists():
        return 0

    try:
        previous = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise MalformedManifest(
            f"{MANIFEST_PATH} is not valid JSON ({error}).\n"
            "Signing would restart the version counter at 1, which every phone "
            "on a higher version would refuse.\n"
            "Restore it from git history rather than deleting it."
        ) from error

    version = previous.get("contentVersion")
    if not isinstance(version, int) or isinstance(version, bool) or version < 0:
        raise MalformedManifest(
            f"{MANIFEST_PATH} has contentVersion {version!r}, which is not a "
            "version number.\nSee above: restarting the counter is an outage, "
            "not a fresh start."
        )

    return version


def main():
    signing_key_base64 = os.environ.get("UNTRACK_SIGNING_KEY")
    if not signing_key_base64:
        print("UNTRACK_SIGNING_KEY is not set. Generate one with tools/generate_keys.py.")
        return 2

    private_key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(signing_key_base64))

    # 1. List every content file with its fingerprint.
    files = [
        {"path": path.relative_to(CONTENT_DIR).as_posix(), "sha256": fingerprint(path)}
        for path in find_content_files()
    ]

    # 2. Assemble the manifest.
    try:
        next_version = read_previous_version() + 1
    except MalformedManifest as error:
        print(f"error: {error}")
        return 1

    manifest = {
        "contentVersion": next_version,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": files,
    }

    # 3. Sign it, and store the signature alongside.
    signature = private_key.sign(bytes_to_sign(manifest))
    manifest["signature"] = "ed25519:" + base64.b64encode(signature).decode()

    MANIFEST_PATH.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(f"✓ Wrote {MANIFEST_PATH.relative_to(REPO_ROOT)} "
          f"(contentVersion {manifest['contentVersion']}, {len(files)} files).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
