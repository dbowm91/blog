"""Backup integrity verification module.

Provides functions to verify the integrity of SQLite backups using
 various checksums and validation techniques.
"""

import hashlib
import zlib
from pathlib import Path
from typing import Optional, Any

from app.services.backup import (
    is_database_backup_filename,
    prepare_database_backup,
    verify_database_backup,
)


def calculate_checksum(backup_path: Path) -> str:
    """Calculate SHA-256 checksum of a file."""
    sha256 = hashlib.sha256()
    with open(backup_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def verify_backup_integrity(backup_path: Path) -> tuple[bool, str]:
    """Verify a database backup using the shared format-aware pipeline."""
    return verify_database_backup(backup_path)


def verify_backup_set(backup_dir: Path, expected_count: Optional[int] = None) -> dict[str, Any]:
    """Verify all backups in a directory.

    Args:
        backup_dir: Directory containing backup files
        expected_count: If provided, verifies this many backups exist

    Returns:
        Dict with verification results
    """
    results: dict[str, Any] = {
        "total": 0,
        "valid": 0,
        "invalid": 0,
        "backups": [],
    }

    if not backup_dir.exists():
        results["error"] = f"Backup directory not found: {backup_dir}"
        return results

    backup_files = sorted(
        [f for f in backup_dir.iterdir() if f.is_file() and is_database_backup_filename(f.name)],
        key=lambda x: x.stat().st_mtime,
        reverse=True,
    )

    results["total"] = len(backup_files)

    if expected_count is not None and len(backup_files) < expected_count:
        results["warning"] = f"Expected {expected_count} backups, found {len(backup_files)}"

    for backup_file in backup_files:
        is_valid, message = verify_backup_integrity(backup_file)
        results["backups"].append(
            {
                "name": backup_file.name,
                "valid": is_valid,
                "message": message,
                "size": backup_file.stat().st_size,
                "modified": backup_file.stat().st_mtime,
            }
        )
        if is_valid:
            results["valid"] += 1
        else:
            results["invalid"] += 1

    return results


def calculate_backup_crc(backup_path: Path) -> str:
    """Calculate CRC32 over the verified plain SQLite contents of any format."""
    checksum = 0
    with prepare_database_backup(backup_path) as prepared_path, open(prepared_path, "rb") as f:
        while chunk := f.read(8192):
            checksum = zlib.crc32(chunk, checksum)
    return hex(checksum & 0xFFFFFFFF)


def detect_backup_corruption(backup_path: Path) -> tuple[bool, str]:
    """Detect if a backup might be corrupted.

    Uses multiple heuristics to detect potential corruption:
    - File size anomalies (too small, too large)
    - Missing expected tables
    - SQLite header validation

    Args:
        backup_path: Path to the backup file

    Returns:
        Tuple of (is_corrupted, reason)
    """
    if not backup_path.exists():
        return True, "File does not exist"

    size = backup_path.stat().st_size
    if size < 512:
        return True, f"File too small ({size} bytes)"
    if size > 10 * 1024 * 1024 * 1024:
        return True, f"File suspiciously large ({size} bytes)"

    is_valid, message = verify_backup_integrity(backup_path)
    if not is_valid:
        return True, message

    return False, "No corruption detected"
