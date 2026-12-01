import csv
import io

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from contracts.models import BidClick
from contracts.tests.helpers import make_contract


class DashboardTests(TestCase):
    def setUp(self):
        self.roof = make_contract("r1", "Roof repair", naics="238160", state="IL", due_days=3)
        make_contract("c1", "Janitorial services", naics="561720", state="TX", set_aside="", due_days=20)
        make_contract("old", "Closed job", state="IL", due_days=-2)

    def test_numbers_at_the_top(self):
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["open_count"], 2)
        self.assertEqual(response.context["this_week"], 1)
        self.assertEqual(response.context["small_biz"], 1)

    def test_charts_count_by_trade_state_and_agency(self):
        charts = {c["id"]: dict(c["rows"]) for c in self.client.get(reverse("dashboard:home")).context["charts"]}
        self.assertEqual(charts["trades"]["Roofing"], 1)
        self.assertEqual(charts["states"], {"Illinois": 1, "Texas": 1})
        self.assertEqual(sum(charts["agencies"].values()), 2)

    def test_jobs_with_no_trade_or_place_get_a_note(self):
        make_contract("x1", "Research study", naics="541715", state="", city="")
        charts = {c["id"]: c for c in self.client.get(reverse("dashboard:home")).context["charts"]}
        self.assertNotIn("Other", dict(charts["trades"]["rows"]))
        self.assertIn("1 more", charts["trades"]["note"])
        self.assertIn("1 more", charts["states"]["note"])

    def test_filters(self):
        response = self.client.get(reverse("dashboard:home"), {"state": "il", "trade": "nope", "when": "today"})
        self.assertEqual(response.context["params"], {"state": "IL"})
        self.assertEqual(response.context["open_count"], 1)

    def test_bid_clicks_per_day(self):
        user = User.objects.create_user("roofer", password="tin-roof-2026")
        BidClick.objects.create(contract=self.roof, user=user, page="contracts:list")
        BidClick.objects.create(contract=self.roof, page="matches:list")
        response = self.client.get(reverse("dashboard:home"))
        rows = [c for c in response.context["charts"] if c["id"] == "clicks"][0]["rows"]
        self.assertEqual(len(rows), 30)
        self.assertEqual(rows[-1][1], 2)
        self.assertEqual(response.context["clicks_week"], 2)

    def test_too_many_rows_become_other(self):
        from dashboard.views import top
        from collections import Counter
        rows = top(Counter({f"a{i}": 20 - i for i in range(15)}), "Other")
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[-1][0], "Other")
        self.assertEqual(sum(n for _, n in rows), sum(20 - i for i in range(15)))

    def test_csv_download(self):
        response = self.client.get(reverse("dashboard:csv"), {"state": "IL"})
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn("attachment", response["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(response.content.decode())))
        self.assertEqual(rows[0][0], "Title")
        self.assertEqual([r[0] for r in rows[1:]], ["Roof repair"])

    def test_csv_blocks_spreadsheet_formulas(self):
        make_contract("bad", "=HYPERLINK(\"http://x\")", state="IL")
        text = self.client.get(reverse("dashboard:csv")).content.decode()
        self.assertIn("'=HYPERLINK", text)

    def test_link_in_top_bar(self):
        self.assertContains(self.client.get(reverse("core:home")), reverse("dashboard:home"))
