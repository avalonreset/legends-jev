# Changelog

## 0.3.0 - 2026-12-03

- Behavior fix for `signage`: a readable storefront showing a different business no longer passes as `omits_suspect_terms`. The request now carries the core brand in `state.core_brand`, asks a new `core_brand_shown` question, and adds a fourth verdict, `different_business`. The receipt schema moves to `legends-jev/signage-receipt-v2`. It keeps every v1 field and adds `verdict_confidence`, `core_brand_shown`, `core_brand`, and `core_brand_source`.
- Add `derive_core_brand()` to strip whole suspect phrases from a stuffed title. It removes the longest phrase first and never cuts inside a longer word. It refuses with an instruction to pass `--core-brand` when no defensible brand remains. `signage --core-brand` and `signage_request(..., core_brand=...)` / `inspect_signage(..., core_brand=...)` override it, recorded as `core_brand_source: explicit`. Three-argument calls keep working and derive the brand.
- Frozen signage v2 gate (`is_confident_signage()`, SPEC-V2-FROZEN-20261123, from the v2 mismatch evaluation receipts). Verdict confidence must be at least 0.80.
  - `supports_full_title` needs sign, core brand and suspect terms each at least 0.70.
  - `omits_suspect_terms` needs sign and core brand at least 0.70 and suspect terms at most 0.25, tightened from 0.35.
  - `different_business` needs sign at least 0.70 and core brand at most 0.25.
  - `obstructed_or_no_sign` needs sign at most 0.35.
  - Logo-only marks without readable lettering abstain to operator review. The paired street-view questions are unchanged.
- Add explicit opt-in `262k` long-context support via `--long-context` (`preview`, `decide`, `ocr`, `signage`) and `long_context=False` in `provider.call()`, `provider.request_headers()`, `core.decide()`, `core.inspect_ocr()`, and `core.inspect_signage()`. Attaches `TypeSafe-Danger-Zone-Long-Context: true` only when explicitly requested, keeping TypeSafe's default `64k/32k` context limits and unchanged default receipt shapes otherwise, and surfacing an explicit latency/accuracy/cost warning in previews and opt-in receipts.
- Bound runtime dependency to `Pillow>=10.0.0,<14` (covering live Pillow `13.0.0`) across `pyproject.toml`, CI, and notices, and refresh `docs/UPSTREAM.md` verification to `2026-12-03` (`jev-1.14.0` parity and rationale for keeping stdlib `urllib` over `typesafe-sdk 0.7.6`).
- Hardening & performance fixes:
  - Harden `refuse_symlink_tree()` across `--output`, `--api-key-file`, `--input`, and `--image` to reject Windows NTFS directory junctions (`os.path.isjunction` on Python 3.12+ and `os.lstat` reparse-tag fallback on Python 3.11 without false-positiving cloud placeholder tags), walk ancestors above CWD for relative paths, and check unnormalized `..` traversal components before lexical collapse.
  - Prefer Pillow C-accelerated `BICUBIC` resampling (with RGBA/transparency flattening onto `(240, 240, 240)` and PNG IDAT decompression-bomb bounds checking) ahead of the pure-Python 8-bit PNG fallback in `_normalize_image_raw()`.
  - Initialize `best_streetview` to `"none"` on unexecuted `inspect_signage()` `operator_fallback` receipts (matching `best_image`) and populate it only after a validated provider response.
  - Enforce streaming zero-copy PNG `IDAT` decompression-bomb bounds and chunk-walk `acTL` detection across all PNG entry points (including in-bounds `280..1568` px images and truncated trailing chunks), strictly validate optional `evidence.images` metadata and clamp `pixel_box()` edges/centers, save/restore `Image.MAX_IMAGE_PIXELS` with `DecompressionBombWarning` escalation and non-deprecated `Resampling`, reject NUL-byte paths / non-finite JSON / `RecursionError` cleanly across `core.py`/`provider.py`/`cli.py`, preflight `--output` parent directories and perform atomic `--overwrite` via sibling temp file + `os.replace()`, bound `read_api_key_file()` reads to 4097 bytes, strip unmatched bracket delimiters in `derive_core_brand()`, fail closed on uninspectable `long_context` transports, and enforce pure LF across all tracked text files in `scripts/check_release.py`.
  - Enforce strict 13-byte PNG `IHDR` invariants (valid `(color_type, bit_depth)` pairs, `comp == 0`, `filt == 0`, `interlace in (0, 1)`), reject duplicate `IHDR` chunks, and fail closed in `_check_png_idat_bounds()` on malformed headers; reject overflowing JSON floats (`1e500`) via `parse_float=_parse_finite_float` and enforce deterministic linear-time JSON nesting depth limits across `provider.py` and `cli.py`; enforce `_ALLOWED_IMAGE_ASSET_KEYS` and optional `width`/`height` matching in `validate_image_asset()`; fail closed on empty/whitespace `--api-key-file` and `--output` flags using explicit `is not None` precedence; bound `usage` token counts to `<= 1_000_000_000` in `validate_response()`; and abort `benchmark --execute` on `"response_"` and `"Inverted"` errors.
- Compatibility: `decide`, `direct`, `preview`, `readiness`, `ocr`, `models`, and `benchmark` keep their default schemas, rubrics, thresholds and output shapes. Pillow stays the only runtime dependency.

## 0.2.7 - 2026-12-02

- Ship canonical `cto-legends.com` homepage/documentation URLs, sync vendored `cto-legends` router skill pin (`ff90a8bd2348`), and standardize release artifact checksums.

## 0.2.6 - 2026-11-22

- Sync vendored `cto-legends` router skill pin (`69ddc4f68faa`), enforce LF line endings via `.gitattributes`, and standardize release artifact checksums.

## 0.2.5 - 2026-11-21

- Add `scripts/render_cards.py` and render 7 outlined Legends Font `r1` architecture, plain-english workflow, comparison, agent handoff, message desk, and star-shrine SVG cards under `assets/cards/r1/`.
- Rewrite `README.md` with visual architecture cards, explicit `280..1568` px in-process normalization and `pixel_box` coordinate reversal documentation, collapsible reference drawers, and evergreen ecosystem links.
- Include `assets/cards/r1/*.svg` in `MANIFEST.in` and enforce SVG card presence, XML/dash hygiene, and `CITATION.cff` version parity in `scripts/check_release.py`.

## 0.2.4 - 2026-11-11

- Harden image loading and decompression against CWE-409 / CWE-400 bombs: bound initial file reads before allocation, enforce `MAX_IMAGE_DIMENSION = 16384` and `MAX_IMAGE_PIXELS = 25000000` in `parse_image_header()`, bound `zlib.decompressobj().decompress(..., expected + 1)` in `_decode_simple_png_rgb()`, and catch Pillow decompression-bomb and parse exceptions as sanitized `Invalid` errors.
- Prevent `TYPESAFE_API_KEY` header injection and exception leakage (CWE-209 / CWE-93): validate resolved API keys against printable ASCII (`^[\x21-\x7e]{1,512}$`) and catch `http.client.HTTPException` (`InvalidHeader`, `BadStatusLine`, `IncompleteRead`, `LineTooLong`) in `provider.py`.
- Enforce ancestor-chain symlink refusal (`refuse_symlink_tree`) across `--input`, `--image`, `--api-key-file`, and `--output`, and add explicit `--overwrite` support for `--output`.
- Isolate untrusted `--expect-text` and `--locate` values in `ocr_request()` inside `state.expected_texts` and `state.locate_targets` so question instructions remain static strings.
- Align `docs/AGENT-RECIPE.md`, `README.md`, `legends_jev/docs/recipe.md`, `pyproject.toml` (`license-files`), `CITATION.cff`, and `scripts/check_release.py` (`REQUIRED` list).

## 0.2.3 - 2026-11-05

- Eliminate Windows Defender / EDR Law 1 and Law 3 triggers: remove the legacy Windows DPAPI credential helper (`_windows_dpapi_key`) from `legends_jev/provider.py` and remove the legacy PowerShell credential wrapper script. Read `TYPESAFE_API_KEY` strictly from the environment or an explicit `--api-key-file <path>` with `is_symlink()` refusal.
- Remove duplicate `VERSION` and candidate release directory so `pyproject.toml` (`0.2.3`) is the single authoritative version source matching `legends_jev/__init__.py` and `CHANGELOG.md`.
- Add `docs/AGENT-RECIPE.md`, `THIRD_PARTY_NOTICES.md`, `assets/manifest.json`, and `scripts/check_release.py` Gold Standard offline release verification gate, and fix the `README.md` checks badge URL (`actions/workflows/checks.yml`) and dependency description (`Python 3.11+ with Pillow>=10.0.0 for local image normalization and bounding-box geometry`).

## 0.2.2 - 2026-11-04

- Add `Pillow>=10.0.0` to package `dependencies` in `pyproject.toml` and remove the Windows PowerShell `System.Drawing` image-resizing subprocess fallback from `legends_jev/core.py`, eliminating child PowerShell process creation during JPEG/PNG normalization.
- Report `credential_present` in `doctor` and `readiness` (`legends_jev/cli.py`) so agents detect provisioned credentials directly without invoking wrapper scripts.

## 0.2.1 - 2026-10-29

- Raise minimum supported Python runtime to Python 3.11 (`requires-python = ">=3.11"`) across package metadata, documentation, and multi-OS CI.
- Harden `.github/workflows/checks.yml` with 40-character commit SHA action pins, explicit `contents: read` permissions, and `pip>=26.2.2` before package installation.

## 0.2.0 - 2026-10-21

- Upgrade default pinned model to `jev-1.14.0` (released 2026-10-14).
- Add general-purpose `ocr` CLI subcommand and Python API (`ocr_request`, `inspect_ocr`) for optical text verification (`--expect-text`), visual target localization (`--locate`), readability scoring, and state classification (`--choice`) returning `legends-jev/ocr-receipt-v1`.
- Add automatic image dimension normalization (`prepare_image_bytes`, `load_image_entry`) to scale/pad out-of-range screenshots (such as `1920x1080` desktops or small crops) into TypeSafe's required `280..1568` px range and map returned `box` coordinates back to exact original-image pixel coordinates (`pixel_box` with `left`, `top`, `right`, `bottom`, `center_x`, `center_y`).
- Add `signage` CLI subcommand and `inspect_signage` Python helper for bounded storefront, Street View, and logo verification (`legends-jev/signage-receipt-v1`).
- Support optional optical grounding (`evidence.images` / `kind: "optical-image"`) in `decide` envelopes while preserving 100% compatibility with existing text-only `legends-jev/evidence-v1` workflows, offline preview defaults, and operator fallback guarantees.

## 0.1.0 - 2026-09-30

- Bounded typed action advice from supplied text evidence.
- Deterministic eligibility/freshness guards and explicit operator fallback.
- Safe environment provisioning.
- Offline doctor, preview, direct baseline, labeled synthetic benchmark.
- Central router recipe and local-guide discovery.
