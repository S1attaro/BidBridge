from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from contracts.models import BidClick
from contracts.tests.helpers import make_contract
from matches.models import ContractorProfile
from summaries import ai


class AccountTests(TestCase):
    def test_signup_logs_in(self):
        response = self.client.post(reverse("core:signup"), {
            "username": "roofer1", "password": "tin-roof-2026",
        })
        self.assertRedirects(response, reverse("matches:profile"))
        self.assertTrue(User.objects.filter(username="roofer1").exists())
        self.assertEqual(self.client.get(reverse("core:home")).context["user"].username, "roofer1")

    def test_signup_bad_password(self):
        response = self.client.post(reverse("core:signup"), {
            "username": "roofer1", "password": "123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_login_and_logout(self):
        User.objects.create_user("roofer1", password="tin-roof-2026")
        self.client.post(reverse("login"), {"username": "roofer1", "password": "tin-roof-2026"})
        self.assertContains(self.client.get(reverse("core:home")), "Log out")
        self.assertContains(self.client.get(reverse("core:home")), '<span class="show-sm">Matches</span>')
        self.client.post(reverse("logout"))
        self.assertContains(self.client.get(reverse("core:home")), "Get started")


class LimitTests(TestCase):
    """One visitor can't flood the site. Each test starts with empty counts (the cache is a database table)."""

    def setUp(self):
        self.job = make_contract("r1", "Roof replacement", naics="238160", state="IL")

    def test_counts_are_shared_by_all_workers(self):
        self.assertEqual(settings.CACHES["default"]["BACKEND"], "django.core.cache.backends.db.DatabaseCache")

    def test_login_tries_are_limited(self):
        User.objects.create_user("roofer1", password="tin-roof-2026")
        for _ in range(10):
            self.assertEqual(self.client.post(reverse("login"), {"username": "roofer1", "password": "wrong"}).status_code, 200)
        response = self.client.post(reverse("login"), {"username": "roofer1", "password": "tin-roof-2026"})
        self.assertContains(response, "Too many tries", status_code=429)
        other = self.client.post(reverse("login"), {"username": "roofer1", "password": "tin-roof-2026"},
                                 HTTP_X_REAL_IP="2.2.2.2")
        self.assertEqual(other.status_code, 302)

    def test_admin_login_is_limited_too(self):
        for _ in range(10):
            self.client.post("/admin/login/", {"username": "x", "password": "y"})
        self.assertEqual(self.client.post("/admin/login/", {"username": "x", "password": "y"}).status_code, 429)

    def test_opening_the_login_page_is_free(self):
        for _ in range(15):
            self.assertEqual(self.client.get(reverse("login")).status_code, 200)

    def test_signups_are_limited(self):
        for i in range(5):
            self.client.post(reverse("core:signup"), {"username": f"roofer{i}", "password": "tin-roof-2026"})
            self.client.post(reverse("logout"))
        response = self.client.post(reverse("core:signup"), {"username": "roofer9", "password": "tin-roof-2026"})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(User.objects.count(), 5)

    def test_api_is_limited(self):
        url = "/api/contracts/"
        for _ in range(60):
            self.client.get(url)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 429)
        self.assertIn("Too many requests", response.json()["error"])

    def test_csv_is_limited(self):
        for _ in range(20):
            self.assertEqual(self.client.get(reverse("dashboard:csv")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:csv")).status_code, 429)

    def test_bid_click_counted_once_per_visitor_per_day(self):
        url = reverse("contracts:bid_click", args=["r1"])
        for _ in range(5):
            self.assertEqual(self.client.post(url).status_code, 204)
        self.client.post(url, HTTP_X_REAL_IP="2.2.2.2")
        self.assertEqual(BidClick.objects.count(), 2)

    def test_refresh_matches_is_limited_per_user(self):
        user = User.objects.create_user("roofer1", password="tin-roof-2026")
        ContractorProfile.objects.create(user=user, trades=["roofing"], states=["IL"])
        self.client.login(username="roofer1", password="tin-roof-2026")
        for _ in range(10):
            self.assertEqual(self.client.post(reverse("matches:refresh")).status_code, 302)
        self.assertEqual(self.client.post(reverse("matches:refresh")).status_code, 429)

    def test_site_wide_daily_ai_limit_gives_simple_summary(self):
        with patch("summaries.views.DAILY_SITE_LIMIT", 0), patch.object(ai.clients, "post_json") as fake:
            response = self.client.post(reverse("summaries:make", args=["r1"]))
        fake.assert_not_called()
        self.assertContains(response, "Basic summary")
