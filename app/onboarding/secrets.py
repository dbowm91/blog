from __future__ import annotations

import os
import secrets
from pathlib import Path


def generate_secret_key() -> str:
    return secrets.token_hex(32)


def generate_health_secret() -> str:
    return secrets.token_urlsafe(32)


def generate_metrics_secret() -> str:
    return secrets.token_urlsafe(32)


def resolve_secrets(inp: object, existing: dict[str, str] | None = None) -> dict[str, str]:
    existing = existing or {}
    result: dict[str, str] = {}

    result["SECRET_KEY"] = existing.get("SECRET_KEY") or generate_secret_key()
    admin_pw = getattr(inp, "admin_password", "") or ""
    result["ADMIN_PASSWORD"] = existing.get("ADMIN_PASSWORD") or str(admin_pw)
    admin_email = existing.get("ADMIN_EMAIL") or getattr(inp, "admin_email", "") or ""
    if admin_email:
        result["ADMIN_EMAIL"] = str(admin_email)

    if getattr(inp, "enable_newsletter", False) or getattr(inp, "smtp_host", ""):
        smtp_pw = getattr(inp, "smtp_password", "") or ""
        result["SMTP_PASSWORD"] = existing.get("SMTP_PASSWORD") or str(smtp_pw)

    result["HEALTH_CHECK_SECRET"] = existing.get("HEALTH_CHECK_SECRET") or generate_health_secret()
    result["COMMENT_CAPTCHA_SECRET"] = (
        existing.get("COMMENT_CAPTCHA_SECRET") or generate_secret_key()
    )
    result["METRICS_SECRET"] = existing.get("METRICS_SECRET") or generate_metrics_secret()

    if getattr(inp, "enable_backup_encryption", False):
        result["BACKUP_ENCRYPTION_KEY"] = existing.get(
            "BACKUP_ENCRYPTION_KEY"
        ) or secrets.token_hex(32)

    if getattr(inp, "storage_backend", "local") == "s3":
        s3_key = getattr(inp, "s3_access_key", "") or ""
        s3_secret = getattr(inp, "s3_secret_key", "") or ""
        result["S3_ACCESS_KEY"] = existing.get("S3_ACCESS_KEY") or str(s3_key)
        result["S3_SECRET_KEY"] = existing.get("S3_SECRET_KEY") or str(s3_secret)

    return result


def _create_temp_file(path: Path) -> tuple[int, Path]:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    for _ in range(10):
        tmp = path.with_name(f".{path.name}.{secrets.token_hex(16)}.tmp")
        try:
            return os.open(tmp, flags, 0o600), tmp
        except FileExistsError:
            continue
    raise FileExistsError(f"Unable to create a unique temporary file for {path}")


def write_env_file(path: Path, secrets_dict: dict[str, str]) -> None:
    if path.is_symlink():
        raise OSError(f"Refusing to replace symlink at {path}")

    path.parent.mkdir(parents=True, exist_ok=True)
    updates = {key: str(value) for key, value in secrets_dict.items()}
    existing_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines: list[str] = []
    written: set[str] = set()

    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in line:
            key = line.partition("=")[0].strip()
            if key in updates:
                if key not in written:
                    lines.append(f"{key}={updates[key]}")
                    written.add(key)
                continue
        lines.append(line)

    for key, value in updates.items():
        if key not in written:
            lines.append(f"{key}={value}")

    content = "\n".join(lines) + ("\n" if lines else "")
    fd, tmp = _create_temp_file(path)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def read_env_file(path: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    if not path.exists():
        return result

    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
                value = value[1:-1]
            elif len(value) >= 2 and value[0] == "'" and value[-1] == "'":
                value = value[1:-1]
            result[key] = value

    return result
