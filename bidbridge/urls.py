from allauth.socialaccount.providers.google import views as google_views
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.http import Http404
from django.urls import include, path
from django.views.generic import RedirectView

from core.google import only_when_ready
from core.limits import limit

# 10 login tries per visitor every 15 minutes, so passwords can't be guessed quickly.
# The admin login shares the same count.
login_view = limit("login", 10, 15 * 60)(auth_views.LoginView.as_view())
admin.site.login = limit("login", 10, 15 * 60)(admin.site.login)


def not_yet(request, *args, **kwargs):
    raise Http404("Password reset needs email, which isn't set up yet.")


if settings.EMAIL_READY:
    # 5 reset emails per visitor an hour, so nobody can flood someone's inbox.
    reset_view = limit("reset", 5, 60 * 60)(auth_views.PasswordResetView.as_view())
else:
    reset_view = not_yet

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", login_view, name="login"),
    path("accounts/password_reset/", reset_view, name="password_reset"),
    path("accounts/", include("django.contrib.auth.urls")),
    # Sign in with Google. 20 starts per visitor every 15 minutes.
    path("auth/google/login/", limit("google", 20, 15 * 60)(only_when_ready(google_views.oauth2_login))),
    path("auth/google/login/callback/", only_when_ready(google_views.oauth2_callback)),
    # allauth's own login page isn't used. Send people to ours.
    path("auth/login/", RedirectView.as_view(pattern_name="login", query_string=True)),
    path("auth/", include("allauth.urls")),
    path("", include("core.urls")),
    path("contracts/", include("contracts.urls")),
    path("api/", include("contracts.api_urls")),
    path("summary/", include("summaries.urls")),
    path("matches/", include("matches.urls")),
    path("saved/", include("saved.urls")),
    path("dashboard/", include("dashboard.urls")),
]
