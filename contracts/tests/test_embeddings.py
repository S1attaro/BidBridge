import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from contracts import embeddings
from contracts.management.commands import embed_jobs
from contracts.models import Contract
from matches.matching import refresh_matches, score_contracts
from matches.models import ContractorProfile, Match

from .helpers import make_contract


class FakeModel:
    """Stands in for MiniLM: texts that share words get similar vectors."""

    def encode(self, texts, normalize_embeddings=True):
        out = []
        for text in texts:
            v = np.zeros(embeddings.SIZE, dtype=np.float32)
            for word in text.lower().replace(",", " ").replace(":", " ").split():
                v[sum(map(ord, word)) % embeddings.SIZE] += 1
            out.append(v / (np.linalg.norm(v) or 1))
        return np.array(out)


class EmbedTestCase(TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "trade_vectors.json"
        for target, kwargs in [
            (embeddings, {"trade_vectors_path": self.path}),
            (embeddings, {"model_is_installed": True}),
            (embed_jobs.Command, {"get_model": FakeModel()}),
        ]:
            for name, value in kwargs.items():
                patcher = patch.object(target, name, return_value=value)
                patcher.start()
                self.addCleanup(patcher.stop)
        embeddings.load_trade_vectors.cache_clear()
        self.addCleanup(embeddings.load_trade_vectors.cache_clear)

    def embed(self, *args):
        out = StringIO()
        call_command("embed_jobs", *args, stdout=out)
        return out.getvalue()


class EmbedJobsTests(EmbedTestCase):
    def test_makes_vectors_for_open_jobs_and_trades(self):
        make_contract("r1", "Roof replacement")
        make_contract("old", "Closed roof job", due_days=-3)
        out = self.embed()
        self.assertIn("Made vectors for 1 jobs and 19 trades", out)
        vector = embeddings.from_bytes(Contract.objects.get(notice_id="r1").vector)
        self.assertEqual(len(vector), 384)
        self.assertAlmostEqual(float(np.linalg.norm(vector)), 1.0, places=5)
        self.assertIsNone(Contract.objects.get(notice_id="old").vector)
        self.assertEqual(len(embeddings.load_trade_vectors()), 19)

    def test_skips_jobs_that_have_a_vector(self):
        make_contract("r1", "Roof replacement")
        self.embed()
        self.assertIn("for 0 jobs", self.embed())
        self.assertIn("for 1 jobs", self.embed("--all"))

    def test_job_text_starts_with_the_title(self):
        job = make_contract("r1", "Roof replacement", text="Tear off the old roof. " * 200)
        text = embeddings.job_text(job)
        self.assertTrue(text.startswith("Roof replacement"))
        self.assertLessEqual(len(text), embeddings.MAX_CHARS)


class MinilmMatchingTests(EmbedTestCase):
    def setUp(self):
        super().setUp()
        user = User.objects.create_user("roofer", password="tin-roof-2026")
        self.profile = ContractorProfile.objects.create(user=user, trades=["roofing"], states=["IL"])
        # Same words as the roofing trade text, but filed under a building code.
        make_contract("b1", "Roof replacement, shingles, gutters, flashing, leaks", naics="236220", set_aside="")
        make_contract("c1", "Custodial office cleaning", naics="561720", set_aside="")

    def ranked(self):
        return {c.notice_id: method for _, _, c, _, method in score_contracts(self.profile)}

    def test_keywords_alone_miss_it(self):
        # "Roof" isn't the word "Roofing", and the job has a building code, so TF-IDF finds nothing.
        self.assertEqual(self.ranked(), {})
        self.assertEqual(score_contracts(self.profile, use_minilm=False), [])

    def test_minilm_finds_jobs_outside_the_trade_code(self):
        self.embed()
        self.assertEqual(self.ranked(), {"b1": "minilm"})

    def test_reason_says_which_trade_it_looks_like(self):
        self.embed()
        reasons = {c.notice_id: r for _, _, c, r, _ in score_contracts(self.profile)}
        self.assertTrue(reasons["b1"].startswith("Looks like roofing work"))

    def test_best_trade_counts_not_the_average(self):
        self.embed()
        self.profile.trades = ["roofing", "security", "food", "it"]
        # An average of 4 trades would water down the roofing part. The best one still finds b1.
        self.assertIn("b1", self.ranked())

    def test_saved_matches_record_the_method(self):
        self.embed()
        refresh_matches(self.profile)
        self.assertEqual(list(Match.objects.values_list("method", flat=True)), ["minilm"])

    def test_profile_with_no_trade_vectors(self):
        self.embed()
        self.profile.trades = ["not-a-trade"]
        self.assertIsNone(embeddings.profile_vectors(self.profile))
