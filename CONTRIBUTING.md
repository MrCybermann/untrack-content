# Contributing a privacy tip

A tip is one entry in a JSON file under `content/`. You need to know how to change a privacy setting and how to describe it; no Android development is involved. The maintainer reviews every submission before it is signed and delivered.

Two routes exist. The Contribute tab in the app submits a tip through a form and it arrives here as an issue. This page covers the pull-request route.

## Where files live

```
content/apps/<publisher>/<package-id>.json     content/apps/meta/com.instagram.android.json
content/device/<manufacturer>/<skin>.json      content/device/google/pixel.json
```

Folder names are lowercase slugs (letters, numbers, hyphens). An app file is named after the `package` it declares. Adding the first file in a new folder creates the folder.

## Setup

Python 3.9 or newer.

```bash
pip install --require-hashes -r tools/requirements.txt
```

## Add a tip

For an app or device not yet in the catalog, scaffold the file:

```bash
python3 tools/new_suggestion.py app --publisher meta --package com.whatsapp --name WhatsApp
python3 tools/new_suggestion.py device --manufacturer samsung --skin oneui
```

Run it with no arguments to be prompted. For an app already in `content/apps/`, add an entry to its `suggestions` array.

A suggestion looks like this:

```json
{
  "uuid": "9c929e75-bc86-4edf-afcd-23fed94057a2",
  "id": "ig-private-account",
  "impact": "high",
  "category": "account-visibility",
  "audience": ["all"],
  "regions": ["*"],
  "title":     { "en": "Set your account to private" },
  "why":       { "en": "What the setting does when on versus off, and what data it affects." },
  "tradeoffs": { "en": "What you give up, if anything." },
  "steps":     { "en": ["Step 1", "Step 2"] },
  "settingsIntent": "android.settings.PRIVACY_SETTINGS",
  "media": { "type": "webp", "src": "com.instagram.android/ig-private-account.webp",
             "sha256": "<64 hex characters>", "caption": { "en": "…" } },
  "reference": "https://official-help-page"
}
```

Text fields are objects keyed by language. The catalog is English only and the schema accepts no key other than `en`.

### Fields

| Field | Rule |
|---|---|
| `uuid` | Permanent identity, unique across the whole catalog. The app records completion by it. Never change or reuse one. `new_suggestion.py` generates it; by hand: `python3 -c "import uuid; print(uuid.uuid4())"`. |
| `id` | Readable label, unique within its file. Lowercase letters, numbers, hyphens. Rename freely. |
| `impact` | `high`, `medium` or `low`. Weighted 3, 2, 1 in the app's completion score. |
| `category` | One of `advertising`, `account-visibility`, `activity-visibility`, `location`, `data-sharing`, `permissions`, `telemetry`, `parental`. The list must match `Category` in the app's `Submission.kt`; the app repository's CI compares them. |
| `audience` | `["all"]`, `["parental"]`, or both. `parental` shows only when the phone is set up for a child. |
| `regions` | `["*"]` for everywhere, or ISO country codes such as `["DE", "FR"]`. |
| `title`, `why`, `tradeoffs`, `steps` | Required. `steps` is what the person taps, in order, in the words the app's own screens use. |
| `settingsIntent` | Optional. An Android settings action matching `^android\.settings\.[A-Z_]+$` that opens the relevant screen. |
| `media` | Optional. A visual guide; see below. |
| `reference` | Optional. An `https` link to the vendor's own help page. |

App files also carry `package`, `appName`, optionally `publisher`, and optionally `icon` (`.webp` or `.png`, at most 100 KB, committed under `media/`). The app does not read `icon` today. App logos are trademarks of their owners and are not covered by the content licence.

Device files carry `target.manufacturer` and optionally `target.osMin` and `target.osMax`, the Android API levels between which the setting exists.

### Writing the text

Verify the steps against the current version of the app or OS. `why` says what data the setting affects when on versus off. `tradeoffs` says what the person gives up. Keep steps short and in order.

## Visual guides

A guide is an animated WebP under `media/<package-id or device slug>/<suggestion-id>.webp`. Limits, all enforced by CI and by the app: at most 2 MB, longest edge at most 1440 px, two or more animation frames. Record with the phone's screen recorder on a profile with no personal information, convert at about 480 px wide and 12 fps, looping, then record the hash in the suggestion:

```bash
shasum -a 256 media/com.instagram.android/ig-private-account.webp
```

`src` is relative to `media/` and does not start with `media/`. Open the converted file before committing; some encoders collapse low-motion footage into a single frame.

Details are in [media/README.md](media/README.md).

## Before you open a pull request

```bash
git fetch origin
python3 tools/validate_content.py
python3 tools/check_uuid_stability.py --base origin/main
```

Expect `✓ N content file(s) valid.` and a uuid check that passes. The validator checks the schema, folder layout, filenames, identifier uniqueness, guide and icon constraints, and the size limits the app enforces. The uuid check fails when a published `uuid` is missing from your branch; restore it and rename the `id` instead. A deliberate removal is recorded in `content/retired.json` with the uuid, id, reason and date, which the check allows.

Do not edit `content/index.json` and do not run `build_and_sign_manifest.py`. CI generates and signs the manifest on merge, and rejects a change that touches it.

Commit as `feat(content): add <what> for <app>` or `fix(content): correct <what>`, then open the pull request and fill in the template.

## Adding a new app

The tip is reachable through "+ Add an app" in the scan screen as soon as it is published. Automatic detection of an installed app depends on the `<queries>` list compiled into the APK, so it starts with the next app release. The app repository's CI checks daily that every catalogued package is listed.

## Licence

Suggestion text and guide media are contributed under CC BY-SA 4.0. App names and logos remain the trademarks of their owners.
