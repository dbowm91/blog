"""Shared rate limiting constants.

Flask-Limiter's storage backend tracks request counts for the limits declared
here and applied with the ``@limiter.limit`` decorator.
"""

PUBLIC_READ_LIMIT = "1200 per minute"
CAPTCHA_CHALLENGE_LIMIT = "30 per minute"
