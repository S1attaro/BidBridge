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
        self.assertContains(response, "ai-tag plain\">Basic<")


class LimitWindowTests(TestCase):
    """The limit window starts at the first use and does not move."""

    def test_slow_steady_use_is_not_locked_out(self):
        from django.core.cache import cache
        from core.limits import used_up
        cache.clear()
        now = [1000.0]
        with patch("core.limits.time.time", lambda: now[0]):
            # 60 a minute, but only one every 50 seconds, for over an hour.
            for _ in range(80):
                self.assertFalse(used_up("api-test", 60, 60))
                now[0] += 50

    def test_fast_use_is_still_blocked(self):
        from django.core.cache import cache
        from core.limits import used_up
        cache.clear()
        for _ in range(3):
            self.assertFalse(used_up("fast-test", 3, 60))
        self.assertTrue(used_up("fast-test", 3, 60))

    def test_old_count_in_cache_does_not_break(self):
        from django.core.cache import cache
        from core.limits import used_up
        cache.set("old-test", 5, 60)
        self.assertFalse(used_up("old-test", 3, 60))


class FooterTests(TestCase):
    def test_footer_says_not_affiliated(self):
        self.assertContains(self.client.get(reverse("core:about")), "Not affiliated with the U.S. government or The Bid Bridge.")


class PasswordResetTests(TestCase):
    def test_reset_is_off_until_email_works(self):
        self.assertEqual(self.client.get("/accounts/password_reset/").status_code, 404)


class PhotoTests(TestCase):
    def test_home_shows_trade_cards_with_counts(self):
        from contracts.tests.helpers import make_contract
        make_contract("r1", naics="238160")
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "Browse by type of work")
        self.assertContains(response, 'href="?trade=roofing#listings"')
        self.assertContains(response, "1 open job<")

    def test_every_photo_has_alt_text(self):
        import re
        html = self.client.get(reverse("core:home")).content.decode() + self.client.get(reverse("core:about")).content.decode()
        for tag in re.findall(r"<img [^>]+>", html):
            self.assertRegex(tag, r'alt="[^"]{10,}"')


class PolishTests(TestCase):
    def test_share_card_tags(self):
        html = self.client.get(reverse("core:home")).content.decode()
        self.assertIn('property="og:image" content="http://testserver/static/img/share.jpg"', html)
        self.assertIn('name="twitter:card" content="summary_large_image"', html)

    def test_job_page_shares_its_own_title(self):
        from contracts.tests.helpers import make_contract
        make_contract("r1", "Roof repair at Peoria")
        html = self.client.get(reverse("contracts:detail", args=["r1"])).content.decode()
        self.assertIn('property="og:title" content="Roof repair at Peoria"', html)

    def test_404_offers_a_way_forward(self):
        response = self.client.get("/contracts/no-such-job/")
        self.assertContains(response, "See open jobs", status_code=404)
