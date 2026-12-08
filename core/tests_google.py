"""Sign in with Google. Google itself is faked, so these run with no keys and no internet."""

from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.google.views import GoogleOAuth2Adapter
from allauth.socialaccount.providers.oauth2.client import OAuth2Client
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

LOGIN = "/auth/google/login/"
CALLBACK = "/auth/google/login/callback/"

KEYS = {
    "GOOGLE_READY": True,
    "SOCIALACCOUNT_PROVIDERS": {
        "google": {
            "APP": {"client_id": "test-id", "secret": "test-secret", "key": ""},
            "SCOPE": ["profile", "email"],
            "AUTH_PARAMS": {"prompt": "select_account"},
            "OAUTH_PKCE_ENABLED": True,
        }
    },
}

# What Google sends back about the person.
ANN = {"sub": "1001", "email": "ann@roofco.com", "email_verified": True,
       "name": "Ann Lee", "given_name": "Ann", "family_name": "Lee"}


class GoogleOffTests(TestCase):
    """Until the keys are in .env, nothing about Google shows or works."""

    def test_no_keys_in_tests(self):
        self.assertFalse(settings.GOOGLE_READY)

    def test_no_button(self):
        self.assertNotContains(self.client.get(reverse("login")), "Continue with Google")
        self.assertNotContains(self.client.get(reverse("core:signup")), "Continue with Google")

    def test_google_urls_are_404(self):
        self.assertEqual(self.client.post(LOGIN).status_code, 404)
        self.assertEqual(self.client.get(CALLBACK).status_code, 404)

    def test_password_login_still_works(self):
        User.objects.create_user("roofer1", password="tin-roof-2026")
        response = self.client.post(reverse("login"), {"username": "roofer1", "password": "tin-roof-2026"})
        self.assertRedirects(response, reverse("matches:list"), fetch_redirect_response=False)


@override_settings(**KEYS)
class GoogleOnTests(TestCase):
    def start(self, next_url=None):
        """Press the button. Returns the state value Google would send back."""
        url = LOGIN + (f"?next={next_url}" if next_url else "")
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        return response, parse_qs(urlparse(response["Location"]).query)

    def finish(self, state, person=ANN):
        """Come back from Google with a code, with Google's answers faked."""
        with patch.object(OAuth2Client, "get_access_token", return_value={"access_token": "tok", "id_token": "x"}), \
             patch.object(GoogleOAuth2Adapter, "_decode_id_token", return_value=dict(person)):
            return self.client.get(CALLBACK, {"code": "abc", "state": state})

    def test_button_on_login_and_signup(self):
        for name in ("login", "core:signup"):
            page = self.client.get(reverse(name))
            self.assertContains(page, "Continue with Google")
            self.assertContains(page, f'action="{LOGIN}')
            self.assertContains(page, 'method="post"')

    def test_login_page_keeps_next(self):
        page = self.client.get(reverse("login") + "?next=/saved/")
        self.assertContains(page, f'action="{LOGIN}?next=%2Fsaved%2F"')

    def test_button_sends_you_to_google(self):
        response, query = self.start()
        self.assertTrue(response["Location"].startswith("https://accounts.google.com/"))
        self.assertEqual(query["client_id"], ["test-id"])
        self.assertTrue(query["redirect_uri"][0].endswith(CALLBACK))
        self.assertIn("code_challenge", query)
        self.assertEqual(query["prompt"], ["select_account"])

    def test_opening_the_start_url_does_not_jump_to_google(self):
        # A plain link can't sign you in. You have to press Continue.
        response = self.client.get(LOGIN)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Continue with Google")

    def test_first_time_makes_an_account_and_asks_for_trade(self):
        _, query = self.start()
        response = self.finish(query["state"][0])
        self.assertRedirects(response, reverse("matches:profile"), fetch_redirect_response=False)
        user = User.objects.get()
        self.assertEqual(user.email, "ann@roofco.com")
        self.assertFalse(user.has_usable_password())
        self.assertTrue(SocialAccount.objects.filter(user=user, provider="google", uid="1001").exists())
        self.assertEqual(self.client.get(reverse("core:home")).context["user"], user)

    def test_second_time_logs_into_the_same_account(self):
        _, query = self.start()
        self.finish(query["state"][0])
        self.client.post(reverse("logout"))
        _, query = self.start()
        response = self.finish(query["state"][0])
        self.assertRedirects(response, reverse("matches:list"), fetch_redirect_response=False)
        self.assertEqual(User.objects.count(), 1)

    def test_next_is_kept(self):
        _, query = self.start(next_url="/saved/")
        self.finish(query["state"][0])
        self.client.post(reverse("logout"))
        _, query = self.start(next_url="/saved/")
        response = self.finish(query["state"][0])
        self.assertRedirects(response, "/saved/", fetch_redirect_response=False)

    def test_same_email_does_not_take_over_an_account(self):
        # Someone who typed Ann's email into their own account must not get into Ann's Google login, or the reverse.
        other = User.objects.create_user("sneaky", email="ann@roofco.com", password="tin-roof-2026")
        _, query = self.start()
        self.finish(query["state"][0])
        ann = User.objects.exclude(pk=other.pk).get()
        self.assertEqual(self.client.get(reverse("core:home")).context["user"], ann)
        self.assertFalse(SocialAccount.objects.filter(user=other).exists())

    def test_bad_state_is_refused(self):
        self.start()
        response = self.finish("not-the-real-state")
        self.assertContains(response, "Couldn't sign in with Google", status_code=401)
        self.assertFalse(User.objects.exists())

    def test_cancel_shows_a_way_back(self):
        _, query = self.start()
        response = self.client.get(CALLBACK, {"error": "access_denied", "state": query["state"][0]}, follow=True)
        self.assertContains(response, "Sign in cancelled")
        self.assertFalse(User.objects.exists())

    def test_starting_is_limited(self):
        for _ in range(20):
            self.client.post(LOGIN)
        self.assertEqual(self.client.post(LOGIN).status_code, 429)


class AllauthPagesTests(TestCase):
    """allauth only handles Google. Its own password pages are off."""

    def test_allauth_login_goes_to_ours(self):
        self.assertRedirects(self.client.get("/auth/login/?next=/saved/"), reverse("login") + "?next=/saved/",
                             fetch_redirect_response=False)

    def test_allauth_signup_and_reset_are_gone(self):
        self.assertEqual(self.client.get("/auth/signup/").status_code, 404)
        self.assertEqual(self.client.get("/auth/password/reset/").status_code, 404)


class PrivacyPageTests(TestCase):
    """Google needs a privacy page to let anyone sign in."""

    def test_page_loads_and_is_in_the_footer(self):
        page = self.client.get(reverse("core:privacy"))
        self.assertContains(page, "We don't sell or share your information.")
        self.assertContains(self.client.get(reverse("core:home")), 'href="/privacy/"')
