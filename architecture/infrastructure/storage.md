# Storage (`app/storage.py`)

Storage abstraction for media files.

## Backends

| Backend | Environment | Purpose |
|---------|-------------|---------|
| Local | `STORAGE_BACKEND=local` (default) | Filesystem storage |
| S3 | `STORAGE_BACKEND=s3` | S3-compatible object storage |

## Local Storage

```python
class LocalStorageBackend(StorageBackend):
    def __init__(self, base_dir: str): ...

    def save(self, filename: str, data: bytes) -> str: ...
    def load(self, filename: str) -> Optional[bytes]: ...
    def delete(self, filename: str) -> bool: ...
    def exists(self, filename: str) -> bool: ...
    def url(self, filename: str) -> str: ...  # Returns /static/uploads/{filename}
    def list_files(self, prefix: str = "") -> list[str]: ...
    def path(self, filename: str) -> str: ...  # Local filesystem path
    def read_header(self, filename: str, length: int = 32) -> bytes: ...
    def open_stream(self, filename: str) -> BinaryIO | None: ...
    def save_path(self, filename: str, path: str) -> str: ...
```

### Streaming hooks

Both backends expose `read_header()` (read leading bytes for signature checks without loading the object), `open_stream()` (return a binary handle for chunked reads; caller closes it), and `save_path()` (store an existing file without buffering it in memory). Public media downloads use these hooks so local and S3 responses never hold a whole object in memory.

## S3 Storage

```python
class S3StorageBackend(StorageBackend):
    def __init__(
        self,
        bucket: str,
        region: str = "us-east-1",
        endpoint: str = "",
        access_key: str = "",
        secret_key: str = "",
        public_url: str = "",
    ): ...

    def save(self, filename: str, data: bytes) -> str: ...
    def load(self, filename: str) -> Optional[bytes]: ...
    def delete(self, filename: str) -> bool: ...
    def exists(self, filename: str) -> bool: ...
    def url(self, filename: str) -> str: ...  # Returns public URL
    def list_files(self, prefix: str = "") -> list[str]: ...
```

**Error Handling Limitation:** `exists()` returns `False` and `list_files()` returns an empty list on any error (network issues, authentication failures, bucket not found, etc.). Callers cannot distinguish between "file does not exist" and "error checking existence" from the return value alone.

## Environment Variables

| Variable | Description |
|----------|-------------|
| `STORAGE_BACKEND` | `local` or `s3` |
| `S3_BUCKET` | S3 bucket name |
| `S3_REGION` | AWS region (default: us-east-1) |
| `S3_ENDPOINT` | S3-compatible endpoint (for MinIO, etc.) |
| `S3_ACCESS_KEY` | AWS access key |
| `S3_SECRET_KEY` | AWS secret key |
| `S3_PUBLIC_URL` | Custom CDN URL |

### The `[storage]` Section of `config.toml`

`[storage]` in `config.toml` is **not** inert. `_storage_settings()` in `app/storage.py`
starts from the environment snapshot taken at import time and then, when an application
context is active, overrides each field with the typed configuration from
`current_app.config["DEVLOG_CONFIG"].storage`. The typed configuration therefore wins over
the environment; the environment remains the fallback for callers outside an app context.

## Module-Level Functions

### `init_storage()`

```python
def init_storage() -> StorageBackend:
```

Creates the storage backend inside the application context, so the local backend resolves the configured upload folder (`UPLOAD_FOLDER`, which the app factory derives from the data directory) and the S3 settings come from the application configuration. Built outside that context the backend fell back to the folder in the source tree, and a deployment that keeps its media outside the installation directory wrote there. The app factory calls it on every start.

### `storage_delete_file()`

```python
def storage_delete_file(filename: str) -> bool:
```

Convenience function to delete a file from the configured storage backend. Returns `True` on success, `False` on failure. Delegates to `get_storage().delete(filename)`.

## Factory Function

```python
def get_storage_backend() -> StorageBackend:
    if STORAGE_BACKEND == "s3":
        return S3StorageBackend(...)
    return LocalStorageBackend(...)

_storage: Optional[StorageBackend] = None

def get_storage() -> StorageBackend:
    """Returns singleton storage instance."""
```

## Image Processing

### `upload_with_processing()`

```python
def upload_with_processing(
    filename: str,
    file_content: bytes,
    generate_variants: bool = True
) -> tuple[str, None] | tuple[None, str]:
```

Saves the image and queues the `generate_image_variants` Celery task. If enqueueing fails (for example, Celery is unavailable), `upload_with_processing()` logs a warning and the upload still succeeds with the original file; running `generate_image_variants` for the stored filename later is the retry path.

### Variant Cleanup on Replacement

When uploading a new image with the same filename, old variants are automatically cleaned up before creating new ones:
- Width prefixes: `400_`, `800_`, `1200_`
- Format suffixes: `.webp`, `.avif`

The cleanup uses prefix matching to find and delete any existing variants for the base filename.

### Responsive Variants

Generated by Celery task (`generate_image_variants`):
- `400_{basename}.webp`
- `800_{basename}.webp`
- `1200_{basename}.webp`
- Original format variants

### S3 Variant Generation Flow

When `STORAGE_BACKEND=s3`:
1. `upload_with_processing()` saves original file to S3
2. Celery task `generate_image_variants()` retrieves file from S3
3. Task generates all responsive variants locally
4. Variants are uploaded back to S3 under same key prefix
5. Local temp files are cleaned up after upload

This differs from local storage where files remain on filesystem throughout processing.

## Categorized Media and Downloads

The admin media library categorizes objects as **image**, **video**, **audio**, or **other** by requiring a matching extension and content signature. Unknown or mismatched files remain Other. The editor-facing catalog is `GET /admin/media/items`; authenticated uploads use `POST /admin/media/upload` with a `category` form field. Both permit authors and admins; media management and deletion remain admin-only. POST remains under global CSRF validation. The shared post/page editor uses separate Media and Attachment pickers over this same catalog: Media inserts inline image/video markup, Attachment inserts forced-download links for every category. Use the catalog's server-classified category and video `mime_type`; browser MIME and filename guesses are not authoritative.

- Images: PNG, JPEG, GIF, and WebP; decoded and verified with Pillow before storage. The extension must match the decoded format, dimensions must be at most `MAX_IMAGE_DIMENSION` (16,384 px), and total pixels across all frames must not exceed `MAX_IMAGE_PIXELS` (40,000,000), rejecting decompression bombs and malformed images with a clear error. Valid images are transposed per EXIF orientation and re-encoded without EXIF/GPS metadata (GIF/WebP animation preserved where practical), so stored originals carry stripped bytes; they then continue through `upload_with_processing()` for responsive variants. Images always use the single-request path, because variant generation needs the whole file.
- Videos: MP4 and WebM with the expected container signature; stored without image processing.
- Audio: MP3, M4A, OGG, WAV, and FLAC validated by container/magic-byte signature (never the browser MIME type); stored as `<uuid>.<ext>` without transcoding. Supported on the single-request path and the chunked protocol.
- Other: arbitrary bytes; stored under a generated `.attachment` object key. The original sanitized name is retained for display/download.
- Size limits: the single-request path is capped at `MAX_UPLOAD_SIZE` (10 MiB by default); video, audio, and other objects above the 8 MiB chunk threshold use the resumable chunked path, which raises the ceiling to `CHUNKED_UPLOAD_MAX_SIZE` (1 GB by default).

Inline `<audio controls>` markup is accepted by the shared Markdown sanitizer only for same-origin upload paths or configured HTTPS storage/CDN origins; event handlers, unsafe attributes, and script/data URLs are stripped. Audio feed enclosures remain deferred. Video, audio, and other files above 8 MB travel over the resumable chunked protocol instead of a single POST, because a single request must fit under every body-size cap on the path. The browser opens a session with `POST /admin/media/chunked/init` (filename, size, category), uploads 4 MB pieces with `PUT /admin/media/chunked/<upload_id>/<index>`, inspects progress with `GET /admin/media/chunked/<upload_id>`, and finalizes with `POST /admin/media/chunked/<upload_id>/complete`; `DELETE /admin/media/chunked/<upload_id>` drops an abandoned session. Chunks are stored under `UPLOAD_FOLDER/.chunked`, which stays out of the library listing, and sessions expire after 24 hours. The server reassembles the parts by streaming them through disk, so peak memory stays flat regardless of file size. The browser keeps the session id in localStorage, so reselecting the same file resumes the transfer instead of restarting it.

Download links use the public `GET /media/download/<key>` route. It accepts generated attachment keys or files whose supported image/video/audio extension matches the content signature; arbitrary unknown storage keys are rejected. Legacy Other objects without generated attachment keys remain visible for management but have no public download link. Responses use `application/octet-stream`, `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, and `Cache-Control: private, no-store`. Downloads stream instead of buffering the whole object: local storage uses `send_file(storage.path(filename), conditional=True)` (range-capable) and S3 reads `open_stream()` in 64 KiB chunks, closing the body on completion or error. The route works with local and S3 storage and does not execute uploaded HTML/SVG/script-like content in the blog origin. Inline image/video/audio embeds continue to use the storage backend URL. S3 `save()` records an inferred media content type and forces `.attachment` objects to `application/octet-stream` with attachment disposition. Local proxy aliases likewise force attachment headers for generated attachment keys.

The media manager's `MEDIA_MAX_FILES` ceiling remains in effect; a truncation warning is shown when the catalog reaches it. Generated responsive image variants are also media objects and may appear in the library. Orphan cleanup only deletes signature-verified images not referenced by `Post.image` or mentioned in post/page Markdown bodies; video, attachment and other objects are preserved because they have no database reference model.

## See Also
- [Celery Tasks](../tasks/celery-tasks.md) - Image variant generation
- [Admin Routes](../routes/admin-routes.md) - Media upload
