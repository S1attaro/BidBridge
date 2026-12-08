from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from contracts.bidding import checklist, job_size, stage
from contracts.models import Contract
from matches.matching import build_reason
from matches.models import ContractorProfile

from .helpers import make_contract


def make_stage(notice_id, notice_type, **kwargs):
    job = make_contract(notice_id, **kwargs)
    Contract.objects.filter(pk=job.pk).update(notice_type=notice_type)
    job.refresh_from_db()
    return job


class StageTests(TestCase):
    def test_only_solicitations_take_bids(self):
        self.assertEqual(stage(make_stage("a", "Solicitation"))["key"], "open")
        self.assertEqual(stage(make_stage("b", "Combined Synopsis/Solicitation"))["key"], "open")
        self.assertEqual(stage(make_stage("c", "Sources Sought"))["key"], "sources")
        self.assertEqual(stage(make_stage("d", "Presolicitation"))["key"], "soon")

    def test_sources_sought_page_says_reply_not_bid(self):
        make_stage("ss1", "Sources Sought")
        response = self.client.get(reverse("contracts:detail", args=["ss1"]))
        self.assertContains(response, "Not taking bids yet.")
        self.assertContains(response, "Reply on SAM.gov")
        self.assertContains(response, "Reply by")
        self.assertNotContains(response, "Bid on SAM.gov")
        self.assertNotContains(response, "<b>SAM.gov registration</b>")

    def test_solicitation_page_says_bid(self):
        make_contract("s1")
        response = self.client.get(reverse("contracts:detail", args=["s1"]))
        self.assertContains(response, "Bid on SAM.gov")
        self.assertContains(response, "Bids due")
        self.assertNotContains(response, "Not taking bids yet")

    def test_list_tags_jobs_not_taking_bids(self):
        make_stage("p1", "Presolicitation", title="Paint the hangar")
        response = self.client.get(reverse("contracts:list"), HTTP_X_PARTIAL="1")
        self.assertContains(response, "Bids open later")
        self.assertContains(response, ">View <")

    def test_can_bid_switch_leaves_out_jobs_not_taking_bids(self):
        make_contract("s1", "Roof repair now")
        make_stage("ss1", "Sources Sought", title="Roof repair later")
        user = User.objects.create_user("roofer", password="tin-roof-2026")
        ContractorProfile.objects.create(user=user, trades=["roofing"], states=["IL"])
        self.client.login(username="roofer", password="tin-roof-2026")
        response = self.client.get(reverse("contracts:list"), {"can_bid": "1"}, HTTP_X_PARTIAL="1")
        self.assertContains(response, "Roof repair now")
        self.assertNotContains(response, "Roof repair later")

    def test_match_reason_doesnt_repeat_the_row(self):
        job = make_stage("ss1", "Sources Sought", set_aside="", due_days=20)
        user = User.objects.create_user("roofer", password="tin-roof-2026")
        profile = ContractorProfile.objects.create(user=user, trades=["roofing"], states=["IL"])
        reason = build_reason(profile, job, True, [])
        self.assertEqual(reason, "")
        self.assertEqual(build_reason(profile, job, False, ["repairs", "cooling"]), "Needs repairs and cooling.")

    def test_calendar_says_reply_due(self):
        make_stage("ss1", "Sources Sought")
        text = self.client.get(reverse("contracts:calendar", args=["ss1"])).content.decode()
        self.assertIn("SUMMARY:Reply due:", text)


class JobSizeTests(TestCase):
    def test_range(self):
        self.assertEqual(job_size("The magnitude of construction is between $1,000,000 and $5,000,000."), "$1M to $5M")
        self.assertEqual(job_size("Magnitude: between $250,000.00 and $500,000.00"), "$250K to $500K")
        self.assertEqual(job_size("magnitude range is between $2.5 million and $5 million"), "$2.5M to $5M")

    def test_footnote_digit_is_ignored(self):
        self.assertEqual(job_size("MAGNITUDE IS BETWEEN $25,000,000.00 AND $100,000,000.004"), "$25M to $100M")

    def test_under(self):
        self.assertEqual(job_size("PROJECT MAGNITUDE: Less than $25,000 TYPE OF CONTRACT"), "Under $25K")

    def test_no_size_given(self):
        self.assertEqual(job_size("Contracts of similar magnitude and complexity."), "")
        self.assertEqual(job_size(""), "")

    def test_size_shows_on_page(self):
        make_contract("big", text="The magnitude of this project is between $1,000,000 and $2,000,000.")
        self.assertContains(self.client.get(reverse("contracts:detail", args=["big"])), "$1M to $2M")


class ChecklistTests(TestCase):
    def titles(self, job):
        return [i["title"] for i in checklist(job)]

    def test_rules_from_sam_fields(self):
        self.assertEqual(self.titles(make_contract("a", set_aside="")), ["SAM.gov registration"])
        self.assertIn("Small businesses only", self.titles(make_contract("b", set_aside="SBA")))
        self.assertIn("Veteran-owned (service-disabled) only", self.titles(make_contract("c", set_aside="SDVOSBC")))

    def test_things_the_posting_mentions(self):
        text = ("A site visit will be held Dec 9. A 20% bid bond is required. Performance and payment bonds "
                "will be required. Davis-Bacon wage determination attached. Follow EM 385-1-1.")
        titles = self.titles(make_contract("a", text=text))
        for title in ["Site visit", "Bid bond", "Performance and payment bonds", "Set wage rates", "Safety rules"]:
            self.assertIn(title, titles)

    def test_drivers_license_is_not_a_trade_license(self):
        titles = self.titles(make_contract("a", text="Bring a valid driver's license and proof of insurance."))
        self.assertNotIn("Licenses", titles)

    def test_work_that_includes_site_visits_is_not_a_site_visit(self):
        titles = self.titles(make_contract("a", text="Provide support during inspections and site visits."))
        self.assertNotIn("Site visit", titles)


class BasicSummaryTests(TestCase):
    def test_basic_summary_fits_the_stage(self):
        job = make_stage("ss1", "Sources Sought", set_aside="SBA")
        text = job.basic_summary["summary"]
        self.assertIn("isn't taking bids yet", text)
        self.assertIn("If it opens for bids, only small businesses can bid.", text)
        self.assertNotIn("Any business can bid", text)

    def test_basic_summary_uses_the_short_title(self):
        job = make_contract("s1", title="Z1DA--550-26-121 Demo Old Boiler Plant B100 (CON)")
        job.tidy()  # Imports do this. The test helper doesn't.
        self.assertNotIn("Z1DA", job.basic_summary["summary"])

    def test_old_saved_basic_summary_is_not_shown(self):
        from summaries.models import ContractSummary
        job = make_stage("ss1", "Sources Sought", set_aside="")
        ContractSummary.objects.create(contract=job, summary="Old words. Any business can bid.", job="Old",
                                       requirements=["5) Install floor finishes"], source="simple")
        response = self.client.post(reverse("summaries:make", args=["ss1"]))
        self.assertNotContains(response, "Any business can bid")
        self.assertNotContains(response, "Install floor finishes")
        self.assertContains(response, "taking bids yet. Businesses")


class ListWordingTests(TestCase):
    def test_list_says_reply_by_for_sources_sought(self):
        make_stage("ss1", "Sources Sought")
        response = self.client.get(reverse("contracts:list"), HTTP_X_PARTIAL="1")
        self.assertContains(response, "Reply by ")


class NoContradictionTests(TestCase):
    def test_job_not_taking_bids_never_says_you_can_bid(self):
        make_stage("ss1", "Sources Sought", set_aside="SBA")
        user = User.objects.create_user("roofer", password="tin-roof-2026")
        ContractorProfile.objects.create(user=user, trades=["roofing"], states=["IL"])
        self.client.login(username="roofer", password="tin-roof-2026")
        self.assertNotContains(self.client.get(reverse("contracts:list"), HTTP_X_PARTIAL="1"), "You can bid")
        self.assertNotContains(self.client.get(reverse("contracts:detail", args=["ss1"])), "You can bid")
