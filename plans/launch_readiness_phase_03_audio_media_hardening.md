# Launch Readiness Phase 03 — Audio Hosting and Media Hardening

> **Plan status: HISTORICAL — shipped.** The outcome is documented in [architecture/infrastructure/storage.md](../architecture/infrastructure/storage.md); this file is the historical record.

**Date:** 2026-12-17  
**Roadmap:** [Launch Readiness](launch_readiness_roadmap.md)  
**Review items:** P1 #6 upload retry, P1 #10 audio story, P1 #11 media privacy/hardening, media documentation.

## Workstreams

### LR-03A — First-class audio

- Add an `audio` category to upload validation and catalog classification in `app/routes/admin/helpers/media.py`: supported extensions (MP3, M4A, OGG, WAV, FLAC) validated by real magic-byte/container signatures, stored as `<uuid>.<ext>`, rejected with clear errors when content does not match. Never trust the browser MIME type alone.
- Accept audio in the admin media library UI (upload selector, category filter/count, card with inline `<audio controls preload="metadata">`, Copy URL/Download as appropriate), the JSON media API, and chunked upload sessions (audio above the chunk threshold). Allow audio keys in `/media/download` and public media serving.
- Allow safe inline `<audio>` authoring: add `audio` and its safe attributes to `app/markdown_config.py`, extend renderer attribute validation (self-hosted/HTTPS URLs only, no event handlers, no script URLs; preserve `controls`, `preload`), style the player in `base.css`/prose CSS, and support audio in `media-picker.js` and the editor picker dialog markup (insert `<audio controls>` / source markup).
- Add tests for signatures (valid/invalid/spoofed), classification, upload storage/failure, media API/category counts, chunked audio, Markdown sanitization (unsafe audio attrs stripped), and picker formatting.
- Update media documentation (`USAGE.md`/architecture docs) to list audio formats, limits, inline authoring, and public-URL note. Feed enclosures remain optional/deferred and are documented as such.

### LR-03B — Image validation and metadata hardening

- Add a real image decode check with a pixel-count cap (and dimension cap) before storage/variant generation; reject decompression bombs/invalid images with a clear error.
- Strip EXIF/GPS metadata from stored images (re-encode/transpose safely, preserving animation where practical; document any format where metadata cannot be stripped). Ensure cover/inline originals use the stripped bytes while responsive variants still generate.
- When Celery variant generation is unavailable, log at warning level and surface an operational retry path/monitoring note (or schedule a safe retry) instead of only debug logging; do not fail the upload when variants are delayed unless storage failed.
- Document attachment public-URL behavior and the CSP/external-media policy in the media guide.

### LR-03C — Upload retry UX

- In `app/static/js/upload.js`, reset `fileInput.value` and clear the upload error when the category changes and after failed/cancelled uploads, so switching category and reselecting the same file retries correctly. Clear success/error state on new selections and keep drag/drop behavior working.
- Add/mock JS regression coverage or an e2e check matching the review's `audio-retry-report.json` scenario.

## Acceptance criteria

- [ ] Audio uploads validate real signatures, store safely, classify as audio, support chunked large files, and appear in library/API counts.
- [ ] Inline `<audio controls src="...">` (and safe source markup) survives rendering only for safe URLs; CSP already permits `media-src 'self'`; unsafe attributes/URLs are stripped.
- [ ] Audio picker insertion and player styling work in editor preview and public posts.
- [ ] Image uploads reject invalid/pixel-bomb files and stored originals carry no EXIF/GPS metadata.
- [ ] Variant-generation failure is observable and upload retry works after category switch/failure.
- [ ] Media documentation matches behavior; focused tests and checks pass.

## Verification

Filled in under `## Completion` after implementation.

## Completion

**Status:** Complete — all listed review items addressed locally.

### What changed

- **LR-03A (first-class audio):** `classify_media` and `upload_media_file` add the `audio` category with container/magic-byte validation for MP3, M4A, OGG, WAV, and FLAC (never trusting browser MIME), stored as `<uuid>.<ext>`. Audio is accepted by the media API and category counts, the admin library UI (upload selector, Audio filter, inline `<audio controls preload="metadata">` card), the chunked protocol (`CHUNKED_CATEGORIES` includes audio), and `/media/download`. The Markdown allowlist adds `audio` and safe `source` attributes with URL/attribute validation; `media-picker.js` and the editor picker insert safe audio markup; player styles were added; `USAGE.md` and architecture docs list formats, limits, inline authoring, public URLs, and deferred feed enclosures.
- **LR-03B (image hardening):** `_save_image` decodes and verifies images with Pillow, requires the decoded format to match the extension, caps `MAX_IMAGE_DIMENSION = 16_384` and `MAX_IMAGE_PIXELS = 40_000_000` across frames, and rejects decompression bombs and malformed files. Valid images are EXIF-transposed and re-encoded without EXIF/GPS metadata (animation preserved for GIF/WebP where practical), then continue through responsive variant generation. `upload_with_processing()` logs a warning when Celery is unavailable so variant generation failure is observable while the upload still succeeds with the original.
- **LR-03C (upload retry):** `upload.js` resets `fileInput.value` and clears upload error/success state when the category changes and after failed or cancelled uploads, so switching category and reselecting the same file retries correctly; drag/drop behavior is preserved.

### Verification

- Focused and full suites covering `tests/test_launch_audio_media.py`, `tests/test_media_authoring.py`, `tests/test_media_chunked.py`, `tests/test_media_markdown.py`, `tests/test_media_serving.py`, `tests/test_storage_coverage.py`, `tests/test_integration.py::TestMediaManagement`, and `tests/test_admin_project_docs_coverage.py::TestDocumentAssets`: full non-e2e suite 6703 passed, 22 skipped in 272.54s.
- `venv/bin/mypy app devlog_cli`: `Success: no issues found in 204 source files`; `ruff check` and format check passed on modified files.
- Browser audio probe: uploaded a generated WAV through `/admin/media`, confirmed the Audio category count and card `<audio>` source, GET returned 200 `audio/x-wav`, playback reached `readyState=4` with 0.3s duration, and the editor picker listed the item and inserted `<audio controls preload="metadata"><source … type="audio/wav"></audio>` into the editor body.
- Not run locally: S3 media streaming, real Celery worker variant generation, cross-browser/device audio playback, and a live transcoding/range scenario.

