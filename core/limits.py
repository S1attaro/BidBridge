"""Limits so one visitor can't flood the site with logins, sign-ups, AI calls, or downloads.

Counts live in the database cache (settings.CACHES), so every gunicorn worker sees the same count.
"""

import time
from functools import wraps

from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import render


def visitor_ip(request):
    """On the server, nginx passes the visitor's address in X-Real-IP (it always overwrites the header,
    so visitors can't fake it). Without it, every visitor would look like 127.0.0.1 and share one limit."""
    return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", "unknown")


def used_up(key, limit, seconds):
    """Count one use of key. Returns True (and doesn't count it) if the limit was already reached.

    The window starts at the first use and does not move. Each save keeps the same end time,
    so a visitor who uses the site slowly all day is never locked out.
    """
    now = time.time()
    saved = cache.get(key)
    if isinstance(saved, tuple) and saved[1] > now:
        uses, ends = saved
    else:
        uses, ends = 0, now + seconds
    if uses >= limit:
        return True
    cache.set(key, (uses + 1, ends), max(1, int(ends - now) + 1))
    return False


def too_many(request, as_json=False):
    if as_json:
        return JsonResponse({"error": "Too many requests. Wait a minute and try again."}, status=429)
    return render(request, "429.html", status=429)


def limit(name, count, seconds, methods=("POST",), per_user=False, as_json=False):
    """Let each visitor (or each logged-in user) use a view `count` times in `seconds`.

    Only requests with one of `methods` are counted, so just opening a form is free.
    """
    def wrap(view):
        @wraps(view)
        def limited_view(request, *args, **kwargs):
            if request.method in methods:
                if per_user and request.user.is_authenticated:
                    who = f"user{request.user.pk}"
                else:
                    who = visitor_ip(request)
                if used_up(f"{name}-{who}", count, seconds):
                    return too_many(request, as_json)
            return view(request, *args, **kwargs)
        return limited_view
    return wrap
