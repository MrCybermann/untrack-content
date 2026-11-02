# Publishing

Maintainer operations: what CI does on a merge, how to confirm a tip reached a phone, what to do when it did not, and the three things done by hand (re-running signing, rotating the key, regenerating dependencies). Contributors need [CONTRIBUTING.md](CONTRIBUTING.md) instead.

## What runs on a push to main

```
push to main
  ├─ validate-content.yml   content/**, media/**, tools/**
  │    validate_content.py · index.json not hand-edited · headroom report · check_uuid_stability.py
  │
  └─ release-content.yml    content/apps/**, content/device/**, media/**
       for up to three attempts:
         fetch main, reset to it
         validate_content.py
         refuse a push that edits index.json
         check_uuid_stability.py --base <last commit that touched index.json>
         build_and_sign_manifest.py  (UNTRACK_SIGNING_KEY on that one process)
         verify_manifest.py
         commit index.json as untrack-bot with [skip ci], push
       purge jsDelivr: media, then content files, then index.json
```

`contentVersion` in `index.json` increases by one on every signing run. Phones accept only a manifest strictly newer than the one they hold. The bot's commit means the next local push needs `git pull --rebase`; a conflict will be on `content/index.json` only, and either side can be taken because the next run regenerates it.

Both workflows install Python packages with `pip install --require-hashes -r tools/requirements.txt`, so a package whose hash is not in that file is not installed.

`validate-content.yml` opens an issue labelled `catalog-limit` when the catalog passes 80% of any limit compiled into the app (file count, largest file, total size, manifest size). One open issue at a time; close it after acting.

## Confirming a publish

```bash
echo -n "jsDelivr: "; curl -s "https://cdn.jsdelivr.net/gh/MrCybermann/untrack-content@main/content/index.json" | grep -o '"contentVersion":[0-9]*'
echo -n "raw:      "; curl -s "https://raw.githubusercontent.com/MrCybermann/untrack-content/main/content/index.json" | grep -o '"contentVersion":[0-9]*'
git show origin/main:content/index.json | grep -o '"contentVersion":[0-9]*'
```

All three should show the same number within seconds of the workflow finishing. The repository is the authority; the CDNs are caches.

On the phone, pull down on the scan list. The app checks at most once per five seconds on a pull and once per thirty minutes on open; the background job checks once a day.

## When a tip does not appear

| Symptom | Cause and action |
|---|---|
| `! [rejected] main -> main (fetch first)` | The bot committed `index.json`. `git pull --rebase`, then push. |
| `contentVersion` did not increase | The signing workflow did not run or failed. It triggers only on `content/apps/**`, `content/device/**` and `media/**`. Check the Actions tab; re-run with "Run workflow" (workflow_dispatch). It needs the `UNTRACK_SIGNING_KEY` secret and `contents: write`. |
| jsDelivr behind raw | The purge step failed. `curl -s "https://purge.jsdelivr.net/gh/MrCybermann/untrack-content@main/content/<path>"` for each changed file, then the same for `content/index.json`. jsDelivr otherwise caches a branch reference for around twelve hours. |
| Tip published but the app does not list the app | A package new to the catalog is detected only after the next app release updates `<queries>`. It is reachable through "+ Add an app". Also check `regions` and `audience`. |
| "This guide couldn't be verified" | The `.webp` was replaced without updating `media.sha256`, or the CDN is serving an older file. Compare `shasum -a 256 media/<path>` with the JSON; if equal, purge `media/<path>`. |
| "The guide didn't load" | `curl -sI "https://cdn.jsdelivr.net/gh/MrCybermann/untrack-content@main/media/<path>" \| head -1`. A 404 means `src` is wrong or the file was not committed; `src` must not start with `media/`. |
| Guide plays as a still image | The encoder collapsed the animation. `validate_content.py` reports the frame count; re-encode with another tool. |
| Someone's completed items came back | A `uuid` changed or was removed. Restore the original uuid; completions return because nothing on the phone was deleted. |

Nothing checks what the CDN serves between a merge and a download. CI verifies at merge and the app verifies at download; the purge keeps the gap to seconds.

## Re-running signing

Actions → "Sign & publish content" → Run workflow. The job signs the current head of `main`, not a past commit.

## Rotating the signing key

The public key is compiled into the app (`BundledContent.PUBLIC_KEY`) and published as `content/pubkey.txt`. There is no in-band rotation: a phone carrying the old public key rejects every manifest signed with the new private key and keeps its current catalog until it installs an app update.

1. `python3 tools/generate_keys.py` prints a new pair and writes nothing to disk.
2. Replace the repository secret `UNTRACK_SIGNING_KEY` with the new private key, and store a copy in a password manager.
3. Commit the new public key to `content/pubkey.txt`.
4. Release an app version with the new key in `BundledContent.kt`. Until that release reaches a phone, that phone receives no new tips.

## Regenerating dependencies

`tools/requirements.in` lists the direct dependencies. `tools/requirements.txt` is generated from it with hashes for every package, direct and transitive. The app repository has the same two files and its CI fails when the pinned versions differ, so regenerate both in the same session:

```bash
pip install pip-tools
pip-compile --generate-hashes --output-file tools/requirements.txt tools/requirements.in
```

Expect `tools/requirements.txt` to list `cryptography`, `jsonschema` and their dependencies, each followed by `--hash=sha256:...` lines. Commit it on its own as `build: regenerate requirements`.
