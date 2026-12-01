"""Make MiniLM vectors for open jobs that don't have one yet. The daily refresh runs it on the server.

    python manage.py embed_jobs           # only jobs with no vector
    python manage.py embed_jobs --all     # redo every open job
"""

import json
import time

from django.core.management.base import BaseCommand, CommandError

from contracts import embeddings
from contracts.filters import open_contracts
from contracts.models import Contract


class Command(BaseCommand):
    help = "Make MiniLM vectors for open jobs and for each trade."

    def add_arguments(self, parser):
        parser.add_argument("--all", action="store_true", help="Redo jobs that already have a vector")
        parser.add_argument("--batch", type=int, default=64)

    def handle(self, *args, **opts):
        if not embeddings.model_is_installed():
            raise CommandError("sentence-transformers isn't installed. Run: pip install -r requirements-embed.txt")
        start = time.time()
        model = self.get_model()

        keys = list(embeddings.TRADE_TEXT)
        vectors = model.encode([embeddings.TRADE_TEXT[k] for k in keys], normalize_embeddings=True)
        path = embeddings.trade_vectors_path()
        path.write_text(json.dumps({
            "model": embeddings.MODEL_NAME,
            "vectors": {k: [round(float(x), 6) for x in v] for k, v in zip(keys, vectors)},
        }))
        embeddings.load_trade_vectors.cache_clear()

        jobs = open_contracts().select_related("summary")
        if not opts["all"]:
            jobs = jobs.filter(vector__isnull=True)
        jobs = list(jobs)
        for i in range(0, len(jobs), opts["batch"]):
            batch = jobs[i:i + opts["batch"]]
            found = model.encode([embeddings.job_text(c) for c in batch], normalize_embeddings=True)
            for job, vector in zip(batch, found):
                job.vector = embeddings.to_bytes(vector)
            Contract.objects.bulk_update(batch, ["vector"])
        self.stdout.write(f"Made vectors for {len(jobs)} jobs and {len(keys)} trades in {time.time() - start:.1f} seconds.")

    def get_model(self):
        return embeddings.load_model()
