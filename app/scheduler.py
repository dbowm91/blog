"""APScheduler newsletter scheduler with file locking.

Multi-worker limitation:
    The scheduler runs in-process with filelock to prevent duplicate
    newsletter sends on a single machine. This does NOT protect across multiple
    machines (e.g., container clusters). For multi-machine deployments, use an
    external scheduler (cron, Celery Beat) or distributed lock (Redis, etcd).
    See DEPLOY.md section 4 for details.
"""

import os
import threading
from datetime import datetime
from typing import Optional, Any, TYPE_CHECKING

from sqlalchemy import func, select, delete

if TYPE_CHECKING:
    from apscheduler.schedulers.background import BackgroundScheduler

__all__ = [
    "init_scheduler",
    "shutdown_scheduler",
    "get_scheduler_status",
    "get_scheduler_health",
    "get_scheduler_next_run",
    "get_pending_newsletter_posts",
]

from filelock import FileLock, Timeout as FileLockTimeout

_scheduler_running = threading.Event()
_scheduler: Optional["BackgroundScheduler"] = None
_last_newsletter_send_lock = threading.Lock()
_last_newsletter_send: Optional[datetime] = None


def get_scheduler_status() -> bool:
    """Return whether the scheduler is running."""
    return _scheduler_running.is_set()


def get_scheduler_next_run() -> Optional[datetime]:
    """Return the next scheduled run time, or None if not running/scheduled."""
    global _scheduler
    if _scheduler is None:
        return None
    try:
        jobs = _scheduler.get_jobs()
        if not jobs:
            return None
        next_job = min(jobs, key=lambda j: j.next_run_time)
        return (
            datetime.fromisoformat(next_job.next_run_time.isoformat())
            if next_job.next_run_time
            else None
        )
    except (AttributeError, KeyError, ValueError):
        return None


def get_scheduler_health() -> dict:
    """Return scheduler health info for monitoring."""
    global _last_newsletter_send
    if _scheduler is None:
        status = "disabled"
    elif _scheduler_running.is_set():
        status = "running"
    else:
        status = "stopped"
    with _last_newsletter_send_lock:
        last_send = _last_newsletter_send
    next_run = get_scheduler_next_run()
    return {
        "status": status,
        "last_newsletter_send": last_send.isoformat() if last_send else None,
        "next_run": next_run.isoformat() if next_run else None,
    }


def get_pending_newsletter_posts() -> list[Any]:
    """Return published posts waiting to be included in the next newsletter."""
    from app.config import NEWSLETTER_MAX_RETRY_ATTEMPTS
    from app.extensions import db
    from app.models import Post

    return list(
        db.session.execute(
            select(Post)
            .filter(
                Post.published,
                Post.published_at.isnot(None),
                Post.newsletter_sent_at.is_(None),
                Post.newsletter_attempts < NEWSLETTER_MAX_RETRY_ATTEMPTS,
            )
            .order_by(Post.published_at.desc())
        )
        .scalars()
        .all()
    )


def send_daily_newsletter(app: Any) -> None:
    lock_path = os.path.join(app.instance_path, "newsletter.lock")
    lock = FileLock(lock_path, timeout=0)
    try:
        lock.acquire()
    except FileLockTimeout:
        app.logger.warning("Could not acquire lock %s, skipping run", lock_path)
        return

    try:
        with app.app_context():
            from app.models import NewsletterDelivery, Post, Subscriber
            from app.email import send_newsletter
            from app.extensions import db
            from app.utils import utc_now
            from app.config import NEWSLETTER_MAX_RETRY_ATTEMPTS

            excluded_posts = (
                db.session.execute(
                    select(Post).filter(
                        Post.published,
                        Post.published_at.isnot(None),
                        Post.newsletter_sent_at.is_(None),
                        Post.newsletter_attempts >= NEWSLETTER_MAX_RETRY_ATTEMPTS,
                    )
                )
                .scalars()
                .all()
            )
            if excluded_posts:
                app.logger.warning(
                    "Newsletter: %d posts excluded after %d retry attempts: %s",
                    len(excluded_posts),
                    NEWSLETTER_MAX_RETRY_ATTEMPTS,
                    [f"id={p.id}, title={p.title}" for p in excluded_posts[:5]],
                )

            posts = get_pending_newsletter_posts()

            if not posts:
                return

            subscriber_count = db.session.execute(
                select(func.count(Subscriber.id))
                .filter_by(confirmed=True)
                .filter(Subscriber.unsubscribed_at.is_(None))
            ).scalar_one_or_none()

            if not subscriber_count:
                app.logger.info("No subscribers to send newsletter to")
                return

            subscribers = db.session.execute(
                select(Subscriber)
                .filter_by(confirmed=True)
                .filter(Subscriber.unsubscribed_at.is_(None))
            ).scalars()

            post_ids = [post.id for post in posts]
            delivery_rows = (
                db.session.execute(
                    select(NewsletterDelivery).where(NewsletterDelivery.post_id.in_(post_ids))
                )
                .scalars()
                .all()
            )
            delivered_by_subscriber: dict[int, set[int]] = {}
            for row in delivery_rows:
                delivered_by_subscriber.setdefault(row.subscriber_id, set()).add(row.post_id)

            def record_delivery(subscriber: Any, delivered_posts: list[Any]) -> None:
                for delivered_post in delivered_posts:
                    db.session.add(
                        NewsletterDelivery(post_id=delivered_post.id, subscriber_id=subscriber.id)
                    )

            success = send_newsletter(
                list(posts),
                subscribers,
                subscriber_count,
                delivered_post_ids=delivered_by_subscriber,
                on_delivered=record_delivery,
            )

            if success:
                now = utc_now()
                for post in posts:
                    post.newsletter_sent_at = now
                    post.newsletter_attempts = 0
                db.session.execute(
                    delete(NewsletterDelivery).where(NewsletterDelivery.post_id.in_(post_ids))
                )
                db.session.commit()
                global _last_newsletter_send
                with _last_newsletter_send_lock:
                    _last_newsletter_send = now
            else:
                for post in posts:
                    post.newsletter_attempts = (post.newsletter_attempts or 0) + 1
                db.session.commit()
                app.logger.warning(
                    "Newsletter had failures; %d posts will be retried (attempts incremented)",
                    len(posts),
                )
    finally:
        lock.release()


def cleanup_expired_subscribers(app: Any) -> None:
    """Remove unconfirmed subscribers whose confirmation window has expired."""
    lock_path = os.path.join(app.instance_path, "cleanup.lock")
    lock = FileLock(lock_path, timeout=0)
    try:
        lock.acquire()
    except FileLockTimeout:
        app.logger.warning("Could not acquire lock %s, skipping run", lock_path)
        return

    try:
        with app.app_context():
            from app.models import NewsletterDelivery, Subscriber
            from app.extensions import db
            from app.utils import utc_now

            expired = (
                db.session.execute(
                    select(Subscriber).filter(
                        Subscriber.confirmed.is_(False),
                        Subscriber.expires_at.isnot(None),
                        Subscriber.expires_at < utc_now(),
                    )
                )
                .scalars()
                .all()
            )

            if not expired:
                return

            expired_ids = [sub.id for sub in expired]
            db.session.execute(
                delete(NewsletterDelivery).where(NewsletterDelivery.subscriber_id.in_(expired_ids))
            )
            db.session.execute(delete(Subscriber).where(Subscriber.id.in_(expired_ids)))
            db.session.commit()
            app.logger.info("Cleaned up %d expired unconfirmed subscribers", len(expired))
    finally:
        lock.release()


def publish_scheduled_posts(app: Any) -> None:
    """Auto-publish posts whose scheduled_publish_at time has passed."""
    lock_path = os.path.join(app.instance_path, "scheduled.lock")
    lock = FileLock(lock_path, timeout=0)
    try:
        lock.acquire()
    except FileLockTimeout:
        app.logger.warning("Could not acquire lock %s, skipping run", lock_path)
        return

    try:
        with app.app_context():
            from app.models import Post
            from app.extensions import db
            from app.utils import utc_now
            from app.search import sync_fts_batch
            from app.cache_invalidation import invalidate_post_caches

            now = utc_now()
            posts = (
                db.session.execute(
                    select(Post).filter(
                        Post.published.is_(False),
                        Post.scheduled_publish_at.isnot(None),
                        Post.scheduled_publish_at <= now,
                    )
                )
                .scalars()
                .all()
            )

            if not posts:
                return

            fts_items = []
            for post in posts:
                post.published = True
                post.published_at = now
                post.scheduled_publish_at = None
                fts_items.append((post.id, post.title, post.body, post.summary, True))
            if not sync_fts_batch(fts_items):
                db.session.rollback()
                app.logger.warning(
                    "FTS sync failed during scheduled publish; rolling back %d posts", len(posts)
                )
                return

            db.session.commit()
            invalidate_post_caches()
            from app.webhooks import emit_post_publish_event

            for post in posts:
                emit_post_publish_event(post, False)
            app.logger.info("Auto-published %d scheduled post(s)", len(posts))
    finally:
        lock.release()


def run_daily_backup(app: Any) -> None:
    """Run daily database backup with retention cleanup."""
    from app.services.backup import run_daily_backup as _run_backup

    lock_path = os.path.join(app.instance_path, "backup.lock")
    lock = FileLock(lock_path, timeout=0)
    try:
        lock.acquire()
    except FileLockTimeout:
        app.logger.warning("Could not acquire lock %s, skipping run", lock_path)
        return

    try:
        with app.app_context():
            _run_backup(app)
    finally:
        lock.release()


def init_scheduler(app: Any) -> Optional["BackgroundScheduler"]:
    global _scheduler

    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    import atexit

    from app.config import NEWSLETTER_SEND_TIME, SMTP_HOST

    if _scheduler is not None and _scheduler_running.is_set():
        app.logger.info("Scheduler already running, skipping init")
        return _scheduler

    scheduler = BackgroundScheduler(daemon=True)

    if SMTP_HOST:
        hour, minute = map(int, NEWSLETTER_SEND_TIME.split(":"))
        scheduler.add_job(
            send_daily_newsletter,
            CronTrigger(hour=hour, minute=minute),
            args=[app],
            id="daily_newsletter",
            replace_existing=True,
        )
    else:
        app.logger.info("SMTP_HOST not configured; newsletter scheduler disabled")
    scheduler.add_job(
        cleanup_expired_subscribers,
        CronTrigger(minute="*/5"),
        args=[app],
        id="cleanup_expired_subscribers",
        replace_existing=True,
    )
    scheduler.add_job(
        publish_scheduled_posts,
        CronTrigger(minute="*/5"),
        args=[app],
        id="publish_scheduled_posts",
        replace_existing=True,
    )
    scheduler.add_job(
        run_daily_backup,
        CronTrigger(hour=2, minute=0),
        args=[app],
        id="daily_backup",
        replace_existing=True,
    )
    scheduler.start()
    _scheduler = scheduler
    _scheduler_running.set()

    def _shutdown_scheduler() -> None:
        _scheduler_running.clear()
        scheduler.shutdown(wait=False)

    atexit.register(_shutdown_scheduler)
    return scheduler


def shutdown_scheduler(wait: bool = True) -> None:
    """Shut down the scheduler if it is running."""
    global _scheduler
    if _scheduler is None or not _scheduler_running.is_set():
        return
    _scheduler_running.clear()
    _scheduler.shutdown(wait=wait)
    _scheduler = None
