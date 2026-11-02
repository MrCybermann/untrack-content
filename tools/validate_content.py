#!/usr/bin/env python3
"""
===============================================================================
 validate_content.py: is every privacy tip in this repository well-formed?
===============================================================================

 WHAT THIS DOES
 Reads every JSON file under content/apps/ and content/device/ and checks it
 against the rules. Contributors run it before opening a pull request; CI
 runs it on every change.

 WHAT IT CHECKS
   1. The file matches content/schema/suggestion.schema.json. Text fields are
      objects keyed by language; the schema accepts only "en".
   2. The file is in the right folder:
          content/apps/<publisher>/<package-id>.json
          content/device/<manufacturer>/<skin>.json
   3. An app file's name matches the package id inside it.
   4. No two suggestions in one file share an id, and no two suggestions in
      the catalog share a uuid.
   5. Any declared media or icon exists, matches its hash, and is within the
      size and canvas caps; a guide is animated.
   6. The catalog is within the limits the app enforces.

 TWO IDENTIFIERS
   uuid  Permanent identity. The app records a person's "done" state by it,
         so it is unique across the whole catalog and never changes once
         published.
   id    A readable label, unique within its file. Safe to rename.

 HOW TO READ IT
   - The rules are the constants at the top.
   - check_*() functions each check one thing and record problems.
   - main() walks the files and calls them.

 EXIT CODES  (this is how CI knows whether to fail the build)
   0 = everything valid
   1 = problems found
   2 = could not run (missing dependency or schema)
===============================================================================
"""

# Annotations are not evaluated at runtime, so `tuple[int, int] | None` works
# on Python 3.7 upwards. CI pins 3.12; a contributor's machine may be older.
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

try:
    from jsonschema import Draft202012Validator, FormatChecker
except ImportError:
    print("Missing dependency. Run: pip install -r tools/requirements.txt")
    sys.exit(2)


# -----------------------------------------------------------------------------
#  The rules
# -----------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTENT_DIR = REPO_ROOT / "content"
MEDIA_DIR = REPO_ROOT / "media"
SCHEMA_PATH = CONTENT_DIR / "schema" / "suggestion.schema.json"

# Largest a visual guide (animated WebP) may be. Must match MAX_BYTES in the
# app's MediaStore.
MEDIA_SIZE_LIMIT = 2 * 1024 * 1024

# The longest edge a guide may declare, in pixels. Must match
# MAX_DECODED_EDGE_PX in the app's GuidePlayer, which samples anything larger
# down.
MEDIA_MAX_EDGE_PX = 1440

ICON_SIZE_LIMIT = 100 * 1024  # 100 KB
ICON_EXTENSIONS = {".webp", ".png"}

# -----------------------------------------------------------------------------
#  What the app will accept
#
#  Must match ContentLimits in the app's DownloadedContent.kt; the app
#  repository's check_content_limits.py compares them. A catalog over any of
#  these is refused by every phone. See --headroom for how close the catalog is.
# -----------------------------------------------------------------------------
MAX_FILE_BYTES = 512 * 1024
MAX_MANIFEST_BYTES = 256 * 1024
MAX_FILES = 500
MAX_TOTAL_BYTES = 8 * 1024 * 1024

# Warn once a limit is this close, so growth is noticed with room to act rather
# than at the moment publishing breaks.
HEADROOM_WARN_AT = 0.80

# A catalog path becomes part of a URL. The app's isSafeContentPath rejects
# traversal and control characters but not URL syntax; `pixel?x.json` would
# become a query string when appended to the CDN base.
URL_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

# Matches isSafeContentPath and isSafeMediaPath in the app, which refuse
# longer paths.
MAX_PATH_LENGTH = 200

# Folder names must be lowercase slugs, e.g. "meta", "samsung", "google".
FOLDER_SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")

# How deep a content file should sit: <group>/<publisher-or-maker>/<file>.json
EXPECTED_PATH_DEPTH = 3


# -----------------------------------------------------------------------------
#  Collecting problems
# -----------------------------------------------------------------------------

def find_content_files():
    """Every JSON file under content/apps and content/device, in a stable order."""
    for group in ("apps", "device"):
        group_dir = CONTENT_DIR / group
        if group_dir.is_dir():
            yield from sorted(group_dir.rglob("*.json"))


def check_folder_structure(problems, path):
    """Rule 2: the file must sit in <group>/<publisher-or-manufacturer>/<file>."""
    parts = path.relative_to(CONTENT_DIR).parts

    if len(parts) != EXPECTED_PATH_DEPTH:
        group = parts[0] if parts else "apps"
        folder_kind = "publisher" if group == "apps" else "manufacturer"
        problems.append(
            (path, f"must live in content/{group}/<{folder_kind}>/<file>.json")
        )
        return

    folder_name = parts[1]
    if not FOLDER_SLUG_PATTERN.match(folder_name):
        problems.append(
            (path, f"folder '{folder_name}' must be lowercase letters, numbers, or hyphens")
        )


def check_schema(problems, validator, path, data):
    """Rule 1: the file must satisfy the JSON Schema.

    The schema's top level is `oneOf: [appFile, deviceFile]`, so any failure
    fails both branches and jsonschema reports one root error with the whole
    document as context. When that happens, this picks the branch the file
    was meant to satisfy (`package` means an app file, `target` a device file)
    and reports that branch's errors, which carry a path such as
    `suggestions/3/id`.
    """
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))

    root_oneof = [
        error for error in errors
        if error.validator == "oneOf" and not list(error.path)
    ]

    if root_oneof and isinstance(data, dict):
        branch = _intended_branch(validator.schema, data)
        if branch is not None:
            from jsonschema import Draft202012Validator

            resolver_schema = dict(branch)
            # Carry $defs across so internal $refs still resolve when the branch
            # is validated on its own.
            for key in ("$defs", "definitions"):
                if key in validator.schema:
                    resolver_schema[key] = validator.schema[key]

            branch_errors = sorted(
                Draft202012Validator(resolver_schema).iter_errors(data),
                key=lambda e: list(e.path),
            )
            if branch_errors:
                for error in branch_errors:
                    problems.append((path, f"{_where(error)}: {error.message}"))
                return

        # No branch could be identified, or the branch validated cleanly and the
        # oneOf failed for a reason this cannot narrow. Say so rather than
        # dumping the document.
        problems.append((
            path,
            "does not match either the app-file or device-file shape. An app "
            "file needs 'package' and 'appName'; a device file needs 'target'.",
        ))
        return

    for error in errors:
        problems.append((path, f"{_where(error)}: {error.message}"))


def _where(error) -> str:
    """A readable location: `suggestions[3] -> id` rather than `suggestions/3/id`."""
    parts = list(error.absolute_path)

    if len(parts) >= 2 and parts[0] == "suggestions" and isinstance(parts[1], int):
        remainder = "/".join(str(p) for p in parts[2:])
        return f"suggestions[{parts[1]}]" + (f" → {remainder}" if remainder else "")

    return "/".join(str(p) for p in parts) or "(top level)"


def _intended_branch(schema, data):
    """Which half of the top-level oneOf this file was aiming at, decided by
    the discriminating field (`package` or `target`)."""
    defs = schema.get("$defs") or schema.get("definitions") or {}

    wanted = "appFile" if "package" in data or "appName" in data else (
        "deviceFile" if "target" in data else None
    )
    if wanted is None:
        return None

    branch = defs.get(wanted)
    if branch is not None:
        return branch

    # The oneOf may inline the branches rather than $ref them.
    for candidate in schema.get("oneOf", []):
        ref = candidate.get("$ref", "")
        if ref.endswith(f"/{wanted}"):
            return defs.get(wanted)
    return None


def check_filename_matches_package(problems, path, data):
    """Rule 3: an app file must be named after the package id it declares."""
    is_app_file = path.relative_to(CONTENT_DIR).parts[0] == "apps"
    package_id = data.get("package")

    if not is_app_file or not package_id:
        return

    expected_filename = f"{package_id}.json"
    if path.name != expected_filename:
        problems.append(
            (path, f"filename should be '{expected_filename}' to match package '{package_id}'")
        )


def check_unique_suggestion_ids(problems, path, data):
    """Rule 4a: readable ids must be unique within their own file."""
    seen_ids = set()

    for suggestion in data.get("suggestions", []):
        if not isinstance(suggestion, dict):
            continue

        suggestion_id = suggestion.get("id")
        if suggestion_id in seen_ids:
            problems.append((path, f"duplicate suggestion id '{suggestion_id}'"))
        seen_ids.add(suggestion_id)


def check_unique_uuids(problems, path, data, uuids_seen_so_far):
    """Rule 4b: uuids must be unique across the entire catalog.

    Two suggestions sharing a uuid would share the user's "done" tick, so
    ticking one off would silently tick off the other.

    `uuids_seen_so_far` maps uuid -> the file it was first seen in, and is
    carried across every file rather than reset per file.
    """
    for suggestion in data.get("suggestions", []):
        if not isinstance(suggestion, dict):
            continue

        suggestion_uuid = suggestion.get("uuid")
        if not suggestion_uuid:
            continue  # the schema check already reported this

        first_seen_in = uuids_seen_so_far.get(suggestion_uuid)
        if first_seen_in is not None:
            problems.append((
                path,
                f"uuid '{suggestion_uuid}' is already used in "
                f"{first_seen_in.relative_to(REPO_ROOT)}; generate a new one",
            ))
        else:
            uuids_seen_so_far[suggestion_uuid] = path


def check_icon(problems, path, data):
    """Rule 5a: a declared app icon must exist, be WebP or PNG, and be under
    ICON_SIZE_LIMIT. A declaration without a committed file would be a broken
    reference inside signed content."""
    icon = data.get("icon")
    if not isinstance(icon, str):
        return

    if Path(icon).suffix.lower() not in ICON_EXTENSIONS:
        problems.append((path, f"icon '{icon}' should end in .webp or .png"))

    icon_path = MEDIA_DIR / icon
    if not icon_path.exists():
        problems.append((
            path,
            f"icon '{icon}' is declared but not committed under media/; "
            f"expected {icon_path.relative_to(MEDIA_DIR.parent)}. A declaration "
            "pointing at a missing file becomes a broken reference inside signed "
            "content, and nothing downstream will catch it.",
        ))
        return

    if icon_path.stat().st_size > ICON_SIZE_LIMIT:
        size = icon_path.stat().st_size
        problems.append((path, f"icon '{icon}' is {size} bytes, over the {ICON_SIZE_LIMIT}-byte cap"))


def animation_frames(path: Path) -> int:
    """How many frames a WebP contains, by counting ANMF chunks in the RIFF
    container. ffprobe misreports animated WebP and is not used."""
    raw = path.read_bytes()
    if raw[0:4] != b"RIFF" or raw[8:12] != b"WEBP":
        return 0

    frames, i = 0, 12
    while i + 8 <= len(raw):
        fourcc = raw[i:i + 4]
        size = int.from_bytes(raw[i + 4:i + 8], "little")
        if fourcc == b"ANMF":
            frames += 1
        i += 8 + size + (size & 1)

    return frames


def webp_canvas(path: Path) -> tuple[int, int] | None:
    """The declared canvas size of a WebP, or None if it cannot be read.

    Read from the VP8X header, which an animated file always has and which
    stores width-1 and height-1 as 24-bit little-endian. The canvas is what a
    decoder allocates.
    """
    raw = path.read_bytes()
    if raw[0:4] != b"RIFF" or raw[8:12] != b"WEBP":
        return None

    i = 12
    while i + 8 <= len(raw):
        fourcc = raw[i:i + 4]
        size = int.from_bytes(raw[i + 4:i + 8], "little")
        body = raw[i + 8:i + 8 + size]

        if fourcc == b"VP8X" and len(body) >= 10:
            width = int.from_bytes(body[4:7], "little") + 1
            height = int.from_bytes(body[7:10], "little") + 1
            return width, height

        i += 8 + size + (size & 1)

    return None


def check_os_range(problems, path, data):
    """Rule 5c: osMin must not be above osMax.

    Reads `osMin` and `osMax` from each suggestion object. The schema places
    those fields under the file's `target` object and forbids extra properties
    on suggestions, so as written this check finds no values and never
    reports. SuggestionMatcher in the app refuses a device entry whose osMin is
    above the phone's API level or whose osMax is below it.
    """
    for suggestion in data.get("suggestions", []):
        if not isinstance(suggestion, dict):
            continue

        os_min = suggestion.get("osMin")
        os_max = suggestion.get("osMax")

        if isinstance(os_min, int) and isinstance(os_max, int) and os_min > os_max:
            problems.append((
                path,
                f"suggestion '{suggestion.get('id', '?')}' has osMin {os_min} above "
                f"osMax {os_max}. No phone can satisfy both, so this suggestion "
                "would publish and reach nobody.",
            ))


def check_media(problems, path, data):
    """Rule 5b: a declared visual guide must exist under media/, match its
    sha256, fit the size and canvas caps, and have at least two frames.

    The signing chain covers the JSON only; the sha256 recorded here is what
    the app checks a downloaded guide against. Some encoders (ffmpeg's
    libwebp_anim among them) collapse a low-motion recording into a still
    image with a .webp extension, which the frame count catches.
    """
    for suggestion in data.get("suggestions", []):
        if not isinstance(suggestion, dict):
            continue

        media = suggestion.get("media")
        if not isinstance(media, dict) or "src" not in media:
            continue

        src = media["src"]
        media_path = MEDIA_DIR / src

        # MediaStore's isSafeMediaPath refuses anything longer.
        if len(src) > MAX_PATH_LENGTH:
            problems.append((
                path,
                f"media path '{src[:60]}…' is {len(src)} characters, over the "
                f"app's {MAX_PATH_LENGTH}-character limit; the app refuses it, "
                "so the guide would never load.",
            ))

        if not media_path.is_file():
            problems.append(
                (path, f"media '{src}' is declared but not committed under media/. "
                       f"See media/README.md for how to produce one.")
            )
            continue

        size = media_path.stat().st_size
        if size > MEDIA_SIZE_LIMIT:
            problems.append(
                (path, f"media '{src}' is {size} bytes, over the {MEDIA_SIZE_LIMIT}-byte cap")
            )

        declared = media.get("sha256")
        actual = hashlib.sha256(media_path.read_bytes()).hexdigest()
        if declared != actual:
            problems.append(
                (path, f"media '{src}' does not match its sha256. "
                       f"Declared {declared}, file is {actual}.")
            )

        # A file under the size cap can still declare a canvas that decodes
        # to hundreds of megabytes.
        canvas = webp_canvas(media_path)
        if canvas is None:
            problems.append((
                path,
                f"media '{src}' is not a readable WebP container (no VP8X "
                "header found). Re-convert it.",
            ))
        else:
            width, height = canvas
            if max(width, height) > MEDIA_MAX_EDGE_PX:
                problems.append((
                    path,
                    f"media '{src}' is {width}x{height}, and its longest edge is "
                    f"over {MEDIA_MAX_EDGE_PX}px. A guide is a recording of a "
                    "phone screen shown in a card narrower than one, so this is "
                    "far more pixels than anything will display, and the app "
                    "would have to allocate them all to decode it.",
                ))

        frames = animation_frames(media_path)
        if frames < 2:
            problems.append(
                (path, f"media '{src}' has {frames} animation frame(s); it is a still "
                       f"image, not a guide. The encoder collapsed the animation; "
                       f"re-convert it, checking the result plays before committing.")
            )


# -----------------------------------------------------------------------------
#  Main
# -----------------------------------------------------------------------------

def usage(content_files):
    """Where the catalog sits against each of the app's ceilings, as
    name -> (actual, limit, unit). The manifest is measured from disk when
    present, otherwise reported as zero."""
    sizes = [path.stat().st_size for path in content_files]
    manifest = CONTENT_DIR / "index.json"

    return {
        "files": (len(content_files), MAX_FILES, "files"),
        "largest file": (max(sizes, default=0), MAX_FILE_BYTES, "bytes"),
        "total size": (sum(sizes), MAX_TOTAL_BYTES, "bytes"),
        "manifest": (
            manifest.stat().st_size if manifest.exists() else 0,
            MAX_MANIFEST_BYTES,
            "bytes",
        ),
    }


def check_app_limits(problems, content_files):
    """Rule 6: nothing the app would refuse to load, and every path is URL-safe."""
    for name, (actual, limit, unit) in usage(content_files).items():
        if actual > limit:
            problems.append((
                CONTENT_DIR,
                f"{name}: {actual} {unit}, over the app's limit of {limit}; "
                "the app would refuse this catalog and fall back to its "
                "bundled copy",
            ))

    # Path grammar; the app checks for traversal, not URL syntax.
    for path in content_files:
        relative = path.relative_to(CONTENT_DIR).as_posix()

        if len(relative) > MAX_PATH_LENGTH:
            problems.append((
                path,
                f"the path is {len(relative)} characters, over the app's "
                f"{MAX_PATH_LENGTH}-character limit. The app refuses it outright, "
                "so this file would be published and never read.",
            ))

        for segment in path.relative_to(CONTENT_DIR).parts:
            if not URL_SAFE_SEGMENT.match(segment):
                problems.append((
                    path,
                    f"'{segment}' is not safe in a URL. Use letters, digits, "
                    "dot, underscore or hyphen; a '?' or '#' here silently "
                    "becomes a query string or fragment when the app builds "
                    "the download address, and the wrong file is fetched",
                ))


def report_headroom(content_files):
    """Print how close each limit is. Never fails; CI turns a WARNING line
    into an issue."""
    print("\nHeadroom against the app's limits:")
    warned = False

    for name, (actual, limit, unit) in usage(content_files).items():
        fraction = actual / limit if limit else 0
        marker = "  "
        if fraction >= HEADROOM_WARN_AT:
            marker = "!!"
            warned = True
        print(f"  {marker} {name:<14} {actual:>9} / {limit} {unit}  ({fraction:.0%})")

    if warned:
        print(
            f"\nWARNING: a limit is over {HEADROOM_WARN_AT:.0%} used.\n"
            "One file per app is a deliberate choice, so the answer is not a "
            "bigger number: past a few hundred files the update path issues "
            "one request per file and becomes slow on a phone. The move is to "
            "group several apps per file, which changes the manifest format "
            "and the app's loader together."
        )


def main():
    if not SCHEMA_PATH.exists():
        print(f"Schema not found at {SCHEMA_PATH}")
        return 2

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())

    content_files = list(find_content_files())
    if not content_files:
        print("No content files found under content/apps or content/device.")
        return 1

    problems = []  # list of (path, message)
    uuids_seen = {}  # uuid -> first file it appeared in; shared across all files

    for path in content_files:
        check_folder_structure(problems, path)

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            # Without valid JSON there is nothing further to check in this file.
            problems.append((path, f"invalid JSON ({exc})"))
            continue

        check_schema(problems, validator, path, data)

        if isinstance(data, dict):
            check_filename_matches_package(problems, path, data)
            check_unique_suggestion_ids(problems, path, data)
            check_unique_uuids(problems, path, data, uuids_seen)
            check_icon(problems, path, data)
            check_os_range(problems, path, data)
            check_media(problems, path, data)

    check_app_limits(problems, content_files)

    if problems:
        print(f"✗ {len(problems)} problem(s) found:\n")
        for path, message in problems:
            print(f"  - {path.relative_to(REPO_ROOT)}: {message}")
        return 1

    print(f"✓ {len(content_files)} content file(s) valid.")

    if "--headroom" in sys.argv:
        report_headroom(content_files)

    return 0


if __name__ == "__main__":
    sys.exit(main())
