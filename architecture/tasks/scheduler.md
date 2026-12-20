# APScheduler (`app/scheduler.py`)

In-process scheduled job scheduler. Controlled by the `ENABLE_SCHEDULER` environment variable (default: `false`). When disabled, no scheduler jobs run.

## Jobs

| Job | Schedule | Purpose |
|-----|----------|---------|
| `send_daily_newsletter` | Daily at configured time | Send newsletter to subscribers (only when `SMTP_HOST` is configured) |
| `cleanup_expired_subscribers` | Every 5 minutes (`*/5`) | Remove unconfirmed expired subscribers |
| `publish_scheduled_posts` | Every 5 minutes (`*/5`) | Auto-publish scheduled posts |
| `run_daily_backup` | Daily at 02:00 | Create database backup |

### `send_daily_newsletter`

Runs daily at `NEWSLETTER_SEND_TIME` (default: 08:00):
1. Acquires FileLock (`newsletter.lock`) with `timeout=0` - skips if lock held
2. Queries confirmed subscribers
3. Gets posts where:
   - Published and has `published_at`
   - `newsletter_sent_at` is NULL
   - `newsletter_attempts < NEWSLETTER_MAX_RETRY_ATTEMPTS`
4. **Synchronously** calls `send_newsletter()` directly (not via Celery task)
5. On success: sets `newsletter_sent_at = now` and resets `newsletter_attempts = 0`
6. On failure: increments `newsletter_attempts` for retry

**Retry Logic:** Respects `NEWSLETTER_MAX_RETRY_ATTEMPTS` configuration. Posts with `newsletter_attempts >= NEWSLETTER_MAX_RETRY_ATTEMPTS` are excluded from selection until reset.

**Celery vs. Scheduler:** This job sends newsletters synchronously via `app.email.send_newsletter()`. The Celery `send_newsletter_task` (`app/tasks.py:132`) is separate and used only for manual/ad-hoc sends from the admin dashboard — it is never invoked by the scheduler.

### `cleanup_expired_subscribers`

Runs every 5 minutes (`minute="*/5"`):
1. Finds subscribers past `expires_at` without confirmation
2. Deletes unconfirmed expired records

### `publish_scheduled_posts`

Runs every 5 minutes (`minute="*/5"`):
1. Acquires FileLock (`scheduled.lock`) with `timeout=0` - skips if lock held
2. Finds posts where `scheduled_publish_at <= now` and `published = False`
3. Sets `published = True`, `published_at = now`, clears `scheduled_publish_at`
4. Builds FTS batch items from post data
5. Calls `sync_fts_batch()` to update the FTS5 search index
6. **If FTS sync fails**: rolls back the entire database transaction and logs a warning — posts remain unpublished and will be retried on the next run
7. On success: commits, invalidates tag cache via `invalidate_tag_cache()`

**FTS Rollback Behavior:** The function uses a pre-commit validation pattern. Posts are marked as published in the session but the commit only occurs after `sync_fts_batch()` succeeds. If FTS sync returns `False` (e.g., due to a database error or FTS5 unavailability), the entire batch publish is rolled back. This ensures FTS index consistency with the database — posts never appear published in the DB but missing from search. The posts will be re-selected and re-attempted on the next scheduler cycle (every 5 minutes).

### `run_daily_backup`

Runs daily at 02:00 (`hour=2, minute=0`):
1. Creates backup using `run_daily_backup` imported from `app.services.backup`
2. Respects retention policy

**Naming and policy:** `run_daily_backup()` uses the shared automatic policy: gzip compression is on by default, and a configured `BACKUP_ENCRYPTION_KEY` encrypts the database and uploads archive, producing `.db.gz.gpg` and `.tar.gz.gpg`. Without a key, production logs a warning and leaves the backup compressed but unencrypted. A configured invalid key or unavailable encryption fails closed. The Celery `run_backup_task` and the root `backup.py` default invocation use the same policy. Keep APScheduler enabled on exactly one app container; alternatively, schedule the one-shot Compose service from a host cron/systemd timer, but do not schedule both.

## Celery Queue Reference

Celery tasks use specific queues for different workloads (for reference — APScheduler jobs are in-process direct function calls, not routed through Celery queues):

| Queue | Tasks | Location |
|-------|-------|----------|
| `images` | Image processing | `generate_image_variants` (`app/tasks.py:30`) |
| `newsletter` | Newsletter delivery | `send_newsletter_task` (`app/tasks.py:132`) |
| `webhooks` | Webhook delivery | `deliver_webhook_task` (`app/tasks.py:207`) |
| `email` | Transactional email | `send_confirmation_task` (`app/tasks.py:357`), `send_password_reset_task` (`app/tasks.py:378`) |
| `backup` | Backup tasks | `run_backup_task` (`app/tasks.py:399`) |

## Multi-Worker Deployment

**Important:** APScheduler's FileLock only works on a single machine. In multi-container deployments:
- Each container runs its own APScheduler when `ENABLE_SCHEDULER=true`
- Without external coordination (Redis, etcd), jobs may run on all replicas
- FileLock uses `timeout=0` (non-blocking) - silently skips if lock held
- Set `ENABLE_SCHEDULER=true` on exactly ONE container to prevent duplicate jobs

### FileLock Usage

Each scheduler job acquires a `FileLock` with `timeout=0` before executing. `timeout=0` means non-blocking: if the lock is already held (e.g., by another process on the same machine), the job immediately skips execution with a warning log. This prevents duplicate concurrent runs on a single machine.

**Delivery Status Race:** `_update_delivery_status()` correctness depends on `--concurrency=1` (`docker-compose.yml:66`). If concurrency is increased, multiple workers could update the same delivery status concurrently, causing race conditions where status updates overwrite each other.

| Job Function | Lock File | Purpose |
|-------------|-----------|---------|
| `send_daily_newsletter` | `newsletter.lock` | Prevents duplicate newsletter sends |
| `cleanup_expired_subscribers` | `cleanup.lock` | Prevents duplicate subscriber cleanup |
| `publish_scheduled_posts` | `scheduled.lock` | Prevents duplicate scheduled post publishing |
| `run_daily_backup` | `backup.lock` | Prevents duplicate backup creation |

### FileLock Skip Detection

When FileLock fails to acquire (lock held by another process), the job logs a warning and skips execution:
```
WARNING - Could not acquire lock newsletter.lock, skipping run
```
On a single machine, this is normal behavior (prevents concurrent runs). In multi-container deployments, this indicates that another container is executing the job.

**Multi-container detection:**
- Monitor logs for lock skip warnings appearing simultaneously from different container instances
- If skip warnings appear frequently with no corresponding job execution, the job may be starved
- Track job execution timestamps - if a job runs less frequently than expected, a race condition may be causing repeated skips

### Concurrent Execution Detection

To detect when multiple APScheduler instances execute the same job simultaneously:

1. **Newsletter duplication check:** Query posts for multiple `newsletter_sent_at` events within a short window. Duplicate timestamps within seconds indicate race condition.

2. **Backup count anomaly:** If `run_daily_backup` creates multiple backups within minutes, scaling beyond 1 container is causing duplicate execution.

3. **Log aggregation:** Aggregate container logs and search for concurrent job starts:
   ```
   grep "Starting job" | grep "publish_scheduled_posts" | grep "container-name"
   ```
   Multiple containers reporting job start within the same minute confirms duplicate execution.

4. **Metric emission:** Each job could emit a counter metric (e.g., `scheduler.job.started{job="send_daily_newsletter"}`). Alert when the sum across containers exceeds 1 per schedule interval.

### Alerting Rules

Configure alerts for APScheduler race conditions:

| Alert | Condition | Severity |
|-------|-----------|----------|
| Newsletter duplicate send | Post has multiple `newsletter_sent_at` entries within 60s | Critical |
| Backup duplication | More than 1 backup created within 30 minutes | Warning |
| Job starvation | Lock skip warnings exceed 10 per hour | Warning |
| Scheduler instance count | More than 1 container reporting scheduler status | Critical |

### Scaling Warning

**Never scale the `blog` service beyond 1 container when APScheduler jobs are enabled.** FileLock with `timeout=0` cannot coordinate across container boundaries. Set `ENABLE_SCHEDULER=true` on exactly ONE container. Running multiple replicas with scheduler enabled will cause:
- Duplicate newsletter sends (subscribers receive multiple emails)
- Duplicate backups (multiple processes writing to backup directory)
- Duplicate post publishing (posts marked published multiple times)
- Wasted compute on cleanup jobs

If high availability is required, use Celery Beat instead of APScheduler for scheduled tasks.

## Initialization

`init_scheduler()` is called during `create_app()` only when `ENABLE_SCHEDULER=true` (`app/__init__.py:463`). It has an idempotency guard — calling it twice is safe and returns the existing scheduler instance.

```python
def init_scheduler(app: Flask) -> Optional["BackgroundScheduler"]:
    if _scheduler is not None and _scheduler_running.is_set():
        return _scheduler
    # ... start scheduler ...
```

### Shutdown

`shutdown_scheduler(wait=True)` cleanly shuts down the scheduler and clears the running state. Called during graceful shutdown in `run.py` via `SIGTERM` handler.

### `ENABLE_SCHEDULER`

| Value | Behavior |
|-------|----------|
| `false` (default) | Scheduler not started; no jobs run |
| `true` | Scheduler starts with all configured jobs |

When `ENABLE_SCHEDULER=false`, the app logs: `"APScheduler disabled; set ENABLE_SCHEDULER=true to run scheduled jobs"`.

### Health Status

`get_scheduler_health()` returns a dict with `status`, `last_newsletter_send`, and `next_run`. The `status` field has three possible values:

| Status | Meaning |
|--------|---------|
| `"disabled"` | Scheduler not initialized (`_scheduler is None`) — `ENABLE_SCHEDULER=false` |
| `"running"` | Scheduler initialized and running |
| `"stopped"` | Scheduler initialized but not running |

The health endpoint (`GET /health`) always reports scheduler status — it is not gated on `SMTP_HOST`.

## Celery Worker Requirements

For production deployments, the Celery worker must run with:

| Setting | Value | Location |
|---------|-------|----------|
| `--concurrency=1` | Single worker process | `docker-compose.yml` worker command |
| `worker_prefetch_multiplier=1` | Fetch one task at a time | `app/celery_app.py:29` |

These settings are **required** to prevent:
- Duplicate newsletter sends (multiple workers pulling the same task)
- Race conditions in `_update_delivery_status()` (concurrent status updates)
- Webhook delivery duplication

Combined with `task_acks_late=True` (`app/celery_app.py:34`), tasks are acknowledged only after completion, ensuring reliable delivery even if a worker crashes mid-task.

## Backup Implementation Comparison

There are two separate backup implementations with different capabilities:

| Aspect | APScheduler Backup | Celery Backup |
|--------|-------------------|---------------|
| Entry point | `app/scheduler.py:run_daily_backup` → `app.services.backup.run_daily_backup` | `app/tasks.py:run_backup_task` → `app.services.backup.create_backup` |
| Schedule | Daily at 02:00 (`hour=2, minute=0`) | Manual trigger only (admin/API) |
| Lock | `backup.lock` with `timeout=0` | None (Celery queue isolation) |
| Compression | No | Yes (`compress=True`) |
| Encryption | No | No (`encrypt=False`) |
| Retention | 7 backups (`BACKUP_RETENTION_COUNT`) | 7 backups (`keep=7`) |
| Output format | `blog_YYYYMMDD_HHMMSS.db` | `blog_YYYYMMDD_HHMMSS.db.gz` |
| Encryption support | No | Yes (when `encrypt=True`, uses AES-256-GCM) |
| Backup method | `sqlite3.backup()` API | `sqlite3.backup()` API via `create_backup()` |

Both implementations use the `blog_*.db` naming pattern and share the same retention count of 7. The key difference is that the APScheduler backup is a simple scheduled copy, while the Celery backup supports compression and encryption for production use.

## See Also
- [Celery Tasks](celery-tasks.md) - Async task queue
- [Backup Service](../services/backup.md) - Backup implementation
