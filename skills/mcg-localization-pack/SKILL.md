---
name: mcg-localization-pack
description: Organize already prepared MechCommander Gold localization resources into a self-describing mcg-localization ZIP, validate it with the application importer, and record its compatibility and checksum. Use for assembling or reviewing a localization package; not for translating, generating game assets, editing saves, or building the game.
---

# MCG localization package

Deliver a ZIP that an application supporting `mcg-localization` version 1 can import without assuming the author's directory layout. Start with the author's finished resources, their intended game targets, and redistribution permissions. If the target or member ID is unknown, establish it from the matching game files; do not guess. Do not change translations, create fonts, or include game executables as part of packaging.

A package contains data, not executable hooks, DLLs, native libraries or scripts. The engine implements the supported resource and font capabilities. Do not promise unsupported typography or a particular game edition's compatibility without testing it.

## Manifest and paths

Put a UTF-8 JSON file named `manifest.json` directly at the ZIP root. There must be no enclosing delivery folder. Required fields:

| Field | Value |
| --- | --- |
| `protocol` | Exactly `mcg-localization` |
| `version` | Integer `1` |
| `id` | Nonempty stable package identifier, independent of a local path |
| `title` | Nonempty human-readable package name |
| `locale` | Nonempty language tag, normally a BCP 47 tag such as `fr` |
| `resources` | Array of resource declarations below |

Include `game` metadata describing the tested edition and revision, for example `{"edition":"Author-specified edition","base":"Author-specified revision"}`. This is compatibility information, not an automatic game-version validator. Other descriptive metadata such as provenance is allowed but does not change loading behavior.

Every resource has `kind`, `path` and `sha256`. `path` is the payload's relative path inside this ZIP. `sha256` is the lowercase, 64-character SHA-256 of those exact uncompressed bytes. The manifest does not list or hash itself. Every regular ZIP member other than the manifest must be declared. A payload may be referenced more than once only with the same hash.

The path of a payload has **no implied game meaning**. A `file` resource's `target`, or a `packet` resource's `container` and `member`, determines that meaning. Authors may rearrange payload folders by changing `path` alone; logical targets must stay unchanged.

Use `/` separators and UTF-8 names. Matching folds ASCII case. Do not create paths differing only by ASCII case, duplicate normalized paths or duplicate logical targets. Reject absolute paths, drive letters, empty components, `.` or `..`, control characters, Windows reserved device names, trailing spaces/dots, and `:*?"<>|`. Do not include links, encrypted members, `__MACOSX`, `.DS_Store`, tools, temporary files or unrelated deliverables.

Importer limits are 100,000 ZIP entries, 128 MiB per expanded member, and 1 GiB for either the ZIP or its total expanded members. These are limits, not recommended sizes: allow space for the original archive, extracted cache and a separate writable run copy. The Android importer uses ZIP formats supported by miniz; ordinary unencrypted Deflate ZIPs are suitable.

## Resource declarations

| `kind` | Additional required fields | Meaning |
| --- | --- | --- |
| `file` | `target` | A complete resource at a game-relative path, e.g. `data/art/example.tga`. Supply the bytes the game normally reads at that path. |
| `packet` | `container`, `member` | One unpacked member of a game-relative packet container. `member` is a zero-based unsigned 32-bit integer, not a filename or translated label. Preserve the member's expected data format. |
| `strings` | `table: "mcx"`, `format: "mcg-strings-json-v1"` | Numbered text replacements. The payload is UTF-8 JSON containing `entries`, each with unsigned 32-bit `id` and string `translation`. IDs are the original MCX string IDs, not list positions. |
| `addition` | `role: "font.bitmap"`, `format: "mcz4"` | A prebuilt MCZ4 bitmap font. Existing version-1 packages may use the compatible role `font.cjk`. Declare at most one bitmap font across both roles. |
| `license` | None | License or attribution text for the package's redistributed resources, including fonts. |

Missing replacements use the original resource lookup. An empty string translation is intentional and does not fall back. Duplicate text IDs across resources are invalid. Only the `mcx` numbered-text table is currently supported. Do not add unsupported resource kinds, font formats, addition roles or string formats and assume they will be ignored.

Keep game-format control sequences and field structure intact. Text JSON uses UTF-8 without a BOM or NUL. For translated FIT content, use the UTF-8 text capability while preserving the game's FIT syntax, section names, numeric values, and byte-length limits. Other binary resources retain their expected formats. Never treat a whole PKK or PAK as plain text merely because some members contain text.

`MCZ4` is a supplied binary font capability, not a font-generation request. Its 16-byte header is `MCZ4`, followed by little-endian glyph count, record size `67`, and CRC-32 of the records. Records are sorted by unique Unicode scalar. Each has a 4-byte scalar and three tiers (8, 10 and 12 pixels), each with a one-byte advance followed by that many 16-bit bitmap rows. Advances are at most 16; a zero advance means that tier is absent. The record offsets for tiers are 4, 21 and 42. At least one tier per glyph is present. Prefer all three tiers for every required glyph. Verify the actual package's punctuation and glyph coverage in game. No new font is necessary when the original fonts cover the translation. Complex shaping, bidirectional layout and arbitrary TTF/OTF loading are not promised by this capability.

Include all required upstream font/resource license and attribution texts as `license` resources with hashes. Declare the author's own permission terms as appropriate. A manifest declaration does not grant redistribution rights. Keep unlicensed game content and unrelated original assets out of the deliverable.

## Writable game content

PKK, SOL and MPK may be complete `file` replacements containing translated initial content. Do not declare member-level `packet` overrides for these writable containers. The app seeds them into a fresh private, writable run directory on each new engine launch. New PKK/SOL/MPK files also go there. Reads during that run see the latest writes; deletion does not reveal a lower copy. Background/resume does not reset the directory. None of these runtime modifications are written back to the imported ZIP or immutable cache.

SAV files are player saves and must never be replacement targets. Persistent player settings, including `PREFS.CFG`, `REGISTRY.CFG` and `SYSTEM.CFG`, are not localization targets. Do not modify CD paths or relocate saves. The engine continues writing SAV and settings to its configured user directory, which is the selected game directory on Android. This format does not migrate existing saves between languages or game editions.

## Minimal manifest example

This example is structurally valid and uses a self-made text payload. It demonstrates packaging, not the choice of an appropriate visible string ID for a particular game edition.

`assets/example-text.json` must contain the following line followed by exactly one LF newline:

```json
{"entries":[{"id":1,"translation":"Sample text"}]}
```

The ZIP root's `manifest.json` is:

```json
{
  "protocol": "mcg-localization",
  "version": 1,
  "id": "example.localization",
  "title": "Example localization",
  "locale": "en",
  "game": {"edition": "Author-specified edition", "base": "Author-specified revision"},
  "resources": [
    {
      "kind": "strings",
      "table": "mcx",
      "format": "mcg-strings-json-v1",
      "path": "assets/example-text.json",
      "sha256": "0225ac4b9553e12d7e046aab98206577ba758b9ab86c1a8c8071905ff967cddb"
    }
  ]
}
```

The example requires only those two files. For a real package, substitute verified IDs, content, metadata and freshly calculated hashes. Add license resources when incorporating third-party material. Do not ship the illustrative text as a claimed translation.

## Validation and delivery

1. Inventory every payload and its logical target. Verify target paths and member/text IDs against the intended game edition. Check original formats, encoding, glyph coverage, licenses and duplicate/case conflicts.
2. Compute SHA-256 from the final payload bytes, write the declarations, and create the ZIP with the root manifest. Reopen it, compare its regular-file inventory against the declarations, and recompute every hash. Test a corrupted hash and an unsafe path with disposable copies; the app must reject them without replacing the current selection.
3. Use the **actual application importer**: `Port settings → Localization → Import ZIP`. Successful decompression alone is not validation. Record application version, device/platform, game edition, ZIP hash, package ID, locale, and the import result. Apply and restart, then inspect representative translated images, numbered text, container members and all font tiers in the actual game. Record unsupported or untested features honestly.
4. Make a second package that moves payloads to different relative folders and changes only their manifest `path` fields. Leave logical targets, IDs, payload bytes and hashes unchanged. Import it and confirm the same in-game result. The overall ZIP hash is expected to change.
5. If supplying PKK/SOL/MPK, verify initial localization, subsequent gameplay updates, and fresh-launch reset. Save to an external SAV, restart, then load it and check progress and localized fields. Confirm the source ZIP and cache were not changed and no localized assets were unpacked into the player's game directory. Test disabling the package as well.
6. Deliver the ZIP, its SHA-256, an explicit game-edition compatibility statement and a concise validation record. Keep validation records and screenshots outside the ZIP unless they are intentionally declared resources. Do not include a packer, translation editor, machine-specific path, executable patch or a copy of the game.

Use a disposable game copy for validation. If the task requires silent testing, keep SDL on dummy audio/video drivers and Android emulators headless with audio disabled; never substitute an unannounced visible or audible launch.
