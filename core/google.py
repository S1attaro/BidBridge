"""Small pieces for Sign in with Google (django-allauth)."""

from functools import wraps

from allauth.account.adapter import DefaultAccountAdapter
from django.conf import settings
from django.http import Http404


class QuietAccountAdapter(DefaultAccountAdapter):
    """No "Successfully signed in as ..." pop-up. Our own login doesn't show one either."""

    def add_message(self, *args, **kwargs):
        pass


def only_when_ready(view):
    """404 until the Google keys are in .env, so a half set up button can't break."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not settings.GOOGLE_READY:
            raise Http404("Sign in with Google isn't set up yet.")
        return view(request, *args, **kwargs)

    return wrapper
