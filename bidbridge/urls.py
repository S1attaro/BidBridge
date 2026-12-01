from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core.limits import limit

# 10 login tries per visitor every 15 minutes, so passwords can't be guessed quickly.
# The admin login shares the same count.
login_view = limit("login", 10, 15 * 60)(auth_views.LoginView.as_view())
admin.site.login = limit("login", 10, 15 * 60)(admin.site.login)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/login/", login_view, name="login"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", include("core.urls")),
    path("contracts/", include("contracts.urls")),
    path("api/", include("contracts.api_urls")),
    path("summary/", include("summaries.urls")),
    path("matches/", include("matches.urls")),
    path("saved/", include("saved.urls")),
    path("dashboard/", include("dashboard.urls")),
]
