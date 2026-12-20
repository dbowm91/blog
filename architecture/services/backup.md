# Backup Service (`app/services/backup.py`)

Unified backup service for CLI, scheduler, and cron jobs.

## Features

- **Compression**: Gzip compression support
- **Encryption**: AES-256-GCM encryption with PBKDF2 key derivation (600,000 iterations)
- **Retention**: Configurable backup retention (default: 7), applied to timestamp-correlated database + uploads backup sets
- **API**: Uses SQLite's native `backup()` API for consistency
- **Uploads archive**: Pairs each database backup with a timestamp-matched `blog_<timestamp>_uploads.tar` archive and verifies/restores it safely

## Core Functions

### `resolve_database_file()` and `resolve_backup_dir()`

```python
def resolve_database_file(app: Any) -> str | None
def resolve_backup_dir(app: Any) -> str
```

The single authority for the two data paths. `resolve_database_file()` reads the
live `SQLALCHEMY_DATABASE_URI` (which `create_app()` sets from
`cfg.database.uri`, i.e. `<data_dir>/devlog.sqlite3`) and returns the SQLite
file, or `None` when the backend is not SQLite. `resolve_backup_dir()` resolves
`backup.data_backup_dir` — absolute as configured, otherwise relative to the
directory holding the database, so backups land beside the database.

Every producer and consumer uses these: the admin backup routes
(`_resolve_database_path()`, `_get_backup_dir()` in
`app/routes/admin/helpers/shared.py`), the operational service in
`app/services/operations/backup.py`, the Celery task in `app/tasks.py`, the
scheduled job, and the `/health` backup-freshness check. Never derive either
path independently — that is what previously made the admin UI and the
scheduled job act on different files.

### `create_backup()`

```python
def create_backup(
    db_path: str,
    backup_dir: str,
    compress: bool = False,
    keep: int = 7,
    encrypt: bool = False,
    uploads_dir: str | None = None,
) -> Optional[str]:
```

**Parameters:**
| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `db_path` | `str` | required | Path to source database |
| `backup_dir` | `str` | required | Backup directory |
| `compress` | `bool` | `False` | Gzip compression |
| `keep` | `int` | `7` | Retention count (timestamp-correlated backup sets) |
| `encrypt` | `bool` | `False` | AES-256-GCM encryption with PBKDF2-HMAC-SHA256 key derivation |
| `uploads_dir` | `str \| None` | `None` | Local uploads directory to archive; resolved from the active app context when omitted |

**Returns:** Path to backup file or `None` on failure

**Backup sets and failure handling:** When `uploads_dir` is provided (or resolved from the active app context through `resolve_uploads_dir()`), the backup is a timestamp-correlated set: `blog_<timestamp>.db` with a matching `blog_<timestamp>_uploads.tar`, and matching `.gz`/`.gpg` suffixes when `compress`/`encrypt` are used. Compression and encryption can be combined; compression is applied first, then encryption. The uploads archive is verified before encryption. Any failure discards every member of the incomplete set and `create_backup()` returns `None`.

When S3 storage is active, the uploads archive still covers only the local uploads directory (`UPLOAD_FOLDER`); remote bucket objects are not captured, and a warning is logged. Back up the bucket separately.

### `cleanup_old_backups()`

```python
def cleanup_old_backups(backup_dir: str, keep: int) -> None
```

Removes old backups, keeping only the most recent `keep` backups.

### `run_daily_backup()`

```python
def run_daily_backup(app: Any) -> None
```

Service-level daily backup designed for APScheduler. It uses `create_configured_backup()` with `BACKUP_RETENTION_COUNT` retention. Automatic backups compress by default and encrypt whenever `BACKUP_ENCRYPTION_KEY` is configured. Without a key, production logs a warning and keeps the compressed backup unencrypted; a configured invalid key or unavailable encryption fails closed and removes the incomplete set.

**Behavior:**
- Creates `.db.gz` plus `_uploads.tar.gz`, or `.db.gz.gpg` plus `_uploads.tar.gz.gpg` when a key is configured
- Logs and skips when the database is missing; logs a failure when the set cannot be created
- A failed set is discarded member by member (see `create_backup()`)

### Backup Type Summary

| Path | Backup type | Policy |
|------|-------------|--------|
| `run_daily_backup()` | `.db.gz` or `.db.gz.gpg` with paired uploads archive | Automatic: compress, encrypt when key is set |
| `run_backup_task` (Celery) | `.db.gz` or `.db.gz.gpg` with paired uploads archive | Same automatic policy |
| `backup.py` with no flags | `.db.gz` or `.db.gz.gpg` with paired uploads archive | Same automatic policy |
| Admin UI / `devlog backup create` | User-selected `.db`, `.db.gz`, `.db.gpg`, or `.db.gz.gpg` | Manual flags/checkboxes stay explicit |
| `create_backup()` | Depends on explicit `compress` and `encrypt` arguments | Low-level API; no automatic defaults |

## Verification and Restore Preparation

The supported database format matrix is `.db`, `.db.gz`, `.db.gpg`, and `.db.gz.gpg`. `prepare_database_backup()` decrypts first, decompresses second, copies into a size-bounded temporary directory, and yields only after the SQLite header, non-empty table schema, and `PRAGMA integrity_check` pass. Its temporary files are removed on normal exit and every failure. `verify_database_backup()` uses that same path; `app/backup_integrity.py` delegates to it, and `verify_backup_set()` plus the admin list share `is_database_backup_filename()`.

Uploads archives continue through `verify_uploads_archive()`, `list_uploads_archive()`, and `restore_uploads_archive()`. Their supported suffixes are `.tar`, `.tar.gz`, `.tar.gpg`, and `.tar.gz.gpg`; encrypted combined archives are decrypted before `tarfile` handles gzip.

## Encryption Behavior

When `encrypt=True` is passed to `create_backup()`:

1. Backup is created as unencrypted `.db` file
2. `_encrypt_backup_file()` is called to encrypt in-place
3. If encryption fails (key not loadable, cryptography library missing, or other error), the unencrypted file is **removed**, `create_backup()` returns `None`, and an error is logged
4. Backup creation DOES fail on encryption errors — no unencrypted backup is left on disk

**Note:** If `BACKUP_ENCRYPTION_KEY` is set but cannot be loaded, `_encrypt_backup_file()`
logs a warning and returns `False`; `create_backup()` then removes the plain file and logs
`Backup encryption failed, discarding unencrypted backup`. Encryption therefore never
degrades silently to an unencrypted backup.

### `decrypt_backup_file()`

```python
def decrypt_backup_file(input_path: str, output_path: Optional[str] = None) -> bool
```

Decrypts an AES-256-GCM-encrypted backup file.

**Parameters:**
| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `input_path` | `str` | required | Path to encrypted backup file |
| `output_path` | `str` | `None` | Output path. **Default behavior**: for `.gpg` files (AES-256-GCM encrypted) removes `.gpg` extension; for non-`.gpg` files appends `.decrypted` suffix (e.g., `backup.db.enc` → `backup.db.enc.decrypted`) |

**Returns:** `True` on success, `False` on failure

## Encryption Modules

Three separate encryption modules exist with different key derivation strategies:

### `app/backup_encryption.py` — Backup Encryption

- **Key derivation**: PBKDF2-HMAC-SHA256, 600,000 iterations (NIST SP 800-132)
- **Salt**: 16-byte random salt per encryption
- **Key size**: 32 bytes (AES-256)
- **Nonce**: 12 bytes (AES-GCM recommended)
- **Cipher**: AES-256-GCM (authenticated encryption)
- **Min password**: 12 characters
- **Key source**: dynamically resolved `BACKUP_ENCRYPTION_KEY` process environment, with the public module constant retained as a fallback for compatibility
- **File format**: `salt(16) + nonce(12) + ciphertext + tag(16)`
- **Functions**: `encrypt_backup()`, `decrypt_backup()`, `encrypt_backup_file()`, `decrypt_backup_file()`, `is_encryption_available()`

### Key Configuration

The backup encryption key is resolved dynamically from `BACKUP_ENCRYPTION_KEY`, with the module constant retained for compatibility. If the key is set but encryption is unavailable or the key is invalid/too short, the run fails and any plain intermediate is discarded rather than kept.

### `app/services/encryption.py` — TOTP Secret Encryption

- **Key derivation**: None (direct key from `SECRET_KEY` config)
- **Key handling**: Encodes `SECRET_KEY` as UTF-8, pads/truncates to 32 bytes
- **Cipher**: AES-256-GCM via `AESGCM` (cryptography library)
- **Output**: Base64-encoded `nonce(12) + ciphertext + tag`
- **Used for**: Encrypting TOTP secrets at rest

### `app/webhook_encryption.py` — Webhook Secret Encryption

- **Key derivation**: None (direct 32-byte key from `WEBHOOK_ENCRYPTION_KEY`)
- **Key format**: Accepts 32-byte raw string or 64-character hex string
- **Cipher**: AES-256-GCM via `AESGCM` (cryptography library)
- **Output**: Base64-encoded `nonce(12) + ciphertext + tag`
- **Used for**: Encrypting webhook secrets at rest

## Backup File Naming

```
blog_YYYYMMDD_HHMMSS.db             # Plain
blog_YYYYMMDD_HHMMSS.db.gz          # Gzip compressed
blog_YYYYMMDD_HHMMSS.db.gpg         # AES-256-GCM encrypted
blog_YYYYMMDD_HHMMSS.db.gz.gpg      # Gzip compressed, then AES-256-GCM encrypted
blog_YYYYMMDD_HHMMSS_uploads.tar      # Matching uploads archive
blog_YYYYMMDD_HHMMSS_uploads.tar.gz   # Gzip compressed archive
blog_YYYYMMDD_HHMMSS_uploads.tar.gpg  # AES-256-GCM encrypted archive
blog_YYYYMMDD_HHMMSS_uploads.tar.gz.gpg # Compressed, then encrypted archive
```

**Note:** The `.gpg` extension is historical. Backup encryption uses AES-256-GCM via `app/backup_encryption.py`, not GPG/PGP.

## Uploads Archives

`uploads_archive_path_for_backup(db_backup_path)` maps a database backup filename to its timestamp-paired uploads archive. `create_backup()` builds the archive from the local uploads directory, skips symlinks with a warning, and verifies it before returning.

| Function | Purpose |
|---|---|
| `verify_uploads_archive(path)` | Decrypts when needed, opens the tar, validates every member path/type, and reads every file to confirm integrity |
| `list_uploads_archive(path)` | Returns normalized member paths after the same safety validation |
| `restore_uploads_archive(path, uploads_dir, apply=False)` | Requires `apply=True`; stages extraction beside the target, re-checks member safety, then swaps the staging directory into place (restoring the previous directory if the swap fails) |

Archives reject absolute paths, `..` components, duplicate paths, files descending through files, and anything other than regular files or directories. Restore refuses a root or symlink target and refuses to overwrite a non-directory target. `devlog backup verify-uploads`, `list-uploads`, and `restore-uploads --apply` wrap these helpers.

## Retention Policy

Default: Keep 7 most recent timestamp-correlated backup sets. `cleanup_old_backups()` groups database and uploads archive members by timestamp, retains the newest `keep` sets, and removes every member of expired sets together.

## Usage

### CLI
```bash
python backup.py                 # database + uploads archive
python backup.py --compress      # compressed set
python backup.py --encrypt       # encrypted set
python backup.py --no-uploads    # database only
```
`devlog backup create`, `verify-uploads`, `list-uploads`, and `restore-uploads` are documented in [`architecture/deployment/cli.md`](../deployment/cli.md).

### Celery Task
```python
from app.tasks import run_backup_task
run_backup_task.delay()
```

### Direct Call
```python
from app.services.backup import create_backup
backup_path = create_backup("/path/to/blog.db", "/backups", compress=True)
```

## See Also
- [APScheduler](../tasks/scheduler.md) - Scheduled backups (`run_daily_backup()` at `app/scheduler.py:262`)
- [Celery Tasks](../tasks/celery-tasks.md) - Async task queue