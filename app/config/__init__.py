"""DevLog configuration package.

Provides both the legacy module-level globals (for backward compatibility)
and the new typed DevLogConfig API.

The legacy globals below are re-exported from app.config_legacy for backward
compatibility only. New code should import from app.config.model or
app.config.loader instead.

Legacy names resolve through a module-level ``__getattr__`` and are then cached
in the module globals, so the package imports cleanly regardless of the order
in which ``app.config`` and ``app.config_legacy`` are imported. A cached name
keeps the value it was given: patching ``app.config_legacy`` after the first
read does not change what ``app.config`` exposes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.config.model import (  # noqa: F401
    CONFIG_VERSION,
    SECRET_FIELDS,
    AiConfig,
    AppConfig,
    AdminConfig,
    AuthorConfig,
    BackupConfig,
    CeleryConfig,
    CommentsConfig,
    DatabaseConfig,
    DevLogConfig,
    EmailConfig,
    HealthConfig,
    LoggingConfig,
    MetricsConfig,
    NewsletterConfig,
    PathsConfig,
    RedisConfig,
    SearchConfig,
    SchedulerConfig,
    SecurityConfig,
    ServerConfig,
    SiteConfig,
    StorageConfig,
    ThemesConfig,
    WebhookConfig,
)

from app import config_legacy as _legacy

if TYPE_CHECKING:
    from app.config_legacy import *  # noqa: F403
    from app.config_legacy import (  # noqa: F401
        CHUNKED_UPLOAD_MAX_SIZE,
        LOCKOUT_DURATION_MINUTES,
        MAX_FAILED_ATTEMPTS,
        _env,
        _env_bool,
        _env_str,
        is_production,
    )


_APP_CONFIG_FIELDS = [
    "APP_TITLE",
    "APP_DESCRIPTION",
    "POSTS_PER_PAGE",
    "SECRET_KEY",
    "MAX_VIEWED_POSTS",
    "SESSION_LIFETIME_HOURS",
    "SESSION_IP_BINDING",
    "ADMIN_USERNAME",
    "ADMIN_PASSWORD",
    "SERVER_HOST",
    "SERVER_PORT",
    "DEBUG",
    "AUTHOR_NAME",
    "AUTHOR_ROLE",
    "AUTHOR_AVATAR",
    "BASE_URL",
    "CDN_URL",
    "RELATED_POSTS_COUNT",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "FROM_ADDRESS",
    "SMTP_TIMEOUT",
    "NEWSLETTER_SEND_TIME",
    "CONFIRMATION_EXPIRY_HOURS",
    "TAG_CACHE_TTL_SECONDS",
    "NEWSLETTER_MAX_RETRY_ATTEMPTS",
    "DASHBOARD_PER_PAGE",
    "SUBSCRIBERS_PER_PAGE",
    "MEDIA_PER_PAGE",
    "MEDIA_MAX_FILES",
    "MAX_UPLOAD_SIZE",
    "CHUNKED_UPLOAD_MAX_SIZE",
    "EXPORT_BATCH_SIZE",
    "FTS_RESULT_LIMIT",
    "PAGE_VIEW_BUFFER_SIZE",
    "ANALYTICS_DAYS_MIN",
    "ANALYTICS_DAYS_MAX",
    "TOKEN_ENUMERATION_DELAY",
    "LOGIN_FAILURE_DELAY",
    "PREVIEW_TOKEN_EXPIRY_DAYS",
    "HEALTH_CHECK_SECRET",
    "METRICS_SECRET",
    "ENABLE_METRICS",
    "RATE_LIMIT_STORAGE_URI",
    "REDIS_URL",
    "DATA_BACKUP_DIR",
    "WEBHOOK_TIMEOUT",
    "WEBHOOK_ENCRYPTION_KEY",
    "COMMENT_MIN_LENGTH",
    "COMMENT_MAX_LENGTH",
    "COMMENT_RATE_LIMIT_PER_IP",
    "COMMENT_RATE_LIMIT_PER_POST",
    "COMMENT_NOTIFY_PENDING",
    "COMMENT_SPAM_WORDS",
    "SEARCH_PROVIDER",
    "SEARCH_CONFIG",
    "ENABLE_SCHEDULER",
    "DEVLOG_DATA_DIR",
    "DEVLOG_LOG_DIR",
    "DEVLOG_RUNTIME_DIR",
    "DEVLOG_DATABASE_PATH",
    "DEVLOG_UPLOADS_DIR",
    "DEVLOG_THEMES_DIR",
    "DEVLOG_BACKUPS_DIR",
    "DEVLOG_EXPORTS_DIR",
    "THEME_EXTERNAL_DIR",
    "THEME_ALLOW_EXTERNAL",
    "THEME_STRICT_VALIDATION",
    "THEME_DEFAULT_DARK",
    "THEME_DEFAULT_LIGHT",
    "THEME_DEFAULT_SCHEME",
    "MAX_FAILED_ATTEMPTS",
    "LOCKOUT_DURATION_MINUTES",
]

_TYPED_API = [
    "DevLogConfig",
    "AiConfig",
    "AppConfig",
    "AdminConfig",
    "ServerConfig",
    "AuthorConfig",
    "SiteConfig",
    "EmailConfig",
    "NewsletterConfig",
    "CommentsConfig",
    "ThemesConfig",
    "DatabaseConfig",
    "RedisConfig",
    "CeleryConfig",
    "SchedulerConfig",
    "StorageConfig",
    "HealthConfig",
    "MetricsConfig",
    "BackupConfig",
    "SecurityConfig",
    "WebhookConfig",
    "LoggingConfig",
    "PathsConfig",
    "SearchConfig",
    "SECRET_FIELDS",
    "CONFIG_VERSION",
]

__all__ = _APP_CONFIG_FIELDS + _TYPED_API

_LEGACY_EXPORTS = frozenset(
    (
        *_APP_CONFIG_FIELDS,
        "_env",
        "_env_str",
        "_env_bool",
        "is_production",
        "COMPRESS_ALGORITHM",
    )
)


def __getattr__(name: str) -> Any:
    if name not in _LEGACY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(_legacy, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | _LEGACY_EXPORTS)


if all(hasattr(_legacy, name) for name in _LEGACY_EXPORTS):
    globals().update({name: getattr(_legacy, name) for name in _LEGACY_EXPORTS})
