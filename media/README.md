# Visual guides

A guide is an optional short clip of a suggestion's steps being carried out. Format is animated WebP only.

## Naming

Directory is the app's package id, or the device slug for device files. Filename is the suggestion's `id`.

```
media/com.instagram.android/ig-private-account.webp
media/pixel/delete-advertising-id.webp
```

The suggestion's `media.src` is the path relative to this folder: `com.instagram.android/ig-private-account.webp`.

## Recording and converting

Record with the phone's own screen recorder (a Quick Settings tile on Android), on a profile that carries no personal information, with notifications off. Keep the clip to the one setting, under twenty seconds. Watch the result before committing: names, avatars, message previews and the status bar are the usual leaks, nothing is redacted automatically, and a guide is published permanently.

Convert with any tool that produces animated WebP, at about 480 px wide, 12 fps, quality around 80, looping. Open the converted file; some encoders collapse low-motion footage into a single frame.

Then take the hash and put it in the suggestion's `media.sha256`:

```bash
shasum -a 256 media/com.instagram.android/ig-private-account.webp
```

## Limits

Enforced by `tools/validate_content.py` in CI and by the app at download time.

| Limit | Value |
|---|---|
| File size | at most 2 MB |
| Longest edge | at most 1440 px |
| Frames | two or more |
| Hash | `media.sha256` equals the file's SHA-256 |
| Existence | the file named by `src` is committed |

The app hashes every downloaded guide against `media.sha256` before decoding it. Guides are fetched separately from the signed manifest; the hash inside the signed suggestion is what ties them to it.

## App icons

An app file's optional `icon` field names a `.webp` or `.png` under `media/` of at most 100 KB. The app does not read it today; installed apps show the icon Android provides. App logos are trademarks of their owners and are not covered by [LICENSE-CONTENT.md](../LICENSE-CONTENT.md).
