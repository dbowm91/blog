# Tag Cache (`app/tag_cache.py`)

Tag count caching using flask-caching with TTL-based invalidation.

## Purpose

Provides efficient tag count queries with caching to avoid repeated database hits for the tag cloud/sidebar display.

## Configuration

- `TAG_CACHE_TTL_SECONDS` from `app/config_legacy.py` - Cache timeout (default: 60 seconds)

## Functions

| Function | Source | Description |
|----------|--------|-------------|
| `_build_tag_counts_query()` | `app/tag_cache.py` | Build the raw tag counts query joining `post_tags` with `Post` for published posts |
| `_get_tag_counts_cached()` | `app/tag_cache.py` | Cached tag counts query using `flask_cache.memoize` |
| `_get_tag_counts()` | `app/tag_cache.py` | Main entry point; uses cached version in request context, uncached otherwise |
| `_get_tag_counts_uncached()` | `app/tag_cache.py` | Direct database query (for non-request contexts) |
| `invalidate_tag_cache()` | `app/tag_cache.py` | Clear the memoized cache via `delete_memoized` |

## Cache Invalidation

Cache is invalidated when:
1. A post is created, updated, or deleted (via `invalidate_tag_cache()` calls)
2. The cache expires after `TAG_CACHE_TTL_SECONDS`

Invalidation calls found in:
- `app/routes/admin/posts/editor.py` (`invalidate_tag_cache()`)
- `app/routes/admin/posts/revisions.py` (`invalidate_tag_cache()`)
- `app/routes/admin/posts/manage.py` (`invalidate_tag_cache()`)
- `app/routes/admin/tags.py` (`invalidate_tag_cache()`)
- `app/routes/admin/posts/__init__.py` (`invalidate_tag_cache()`)
- `app/scheduler.py` (import in `publish_scheduled_posts`), `app/scheduler.py` (call in `publish_scheduled_posts`)
- `app/routes/api/tags.py` (`invalidate_tag_cache()`)

## Implementation Details

The cached function uses `flask_cache.memoize` which stores results based on function arguments. Since `_get_tag_counts_cached()` takes no arguments, the result is cached for the TTL duration.

```python
@flask_cache.memoize(timeout=TAG_CACHE_TTL_SECONDS)
def _get_tag_counts_cached() -> dict[Any, Any]:
    rows = _build_tag_counts_query()
    return {row[0]: row[1] for row in rows}
```

## See Also
- [Tag Service](tag.md) - Tag CRUD operations
- `app/config_legacy.py` - `TAG_CACHE_TTL_SECONDS` configuration