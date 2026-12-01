"""MiniLM vectors for job matching.

The model (all-MiniLM-L6-v2) runs only on the PC that refreshes the jobs, since it needs PyTorch.
It turns each open job into 384 numbers and saves them on the job. It also saves one vector per
trade in data/trade_vectors.json. The site only does the cosine math with NumPy, so the server
never needs PyTorch.

    pip install -r requirements-embed.txt     (once, on the PC)
    python manage.py embed_jobs
"""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from django.conf import settings

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
SIZE = 384
# The model reads about 256 word pieces. The start of a posting says the most.
MAX_CHARS = 1200

# What each trade's jobs usually say. Matching compares a job with each of the profile's trades.
TRADE_TEXT = {
    "roofing": "Roofing: roof repair, roof replacement, shingles, metal roof, membrane roof, gutters, flashing, leaks.",
    "plumbing-hvac": "Plumbing, heating, and cooling: HVAC, boiler, chiller, furnace, air conditioning, pipes, water heater, ductwork.",
    "electrical": "Electrical work: wiring, lighting, electrical panels, generators, switchgear, power distribution, fire alarm.",
    "painting": "Painting: interior and exterior painting, coatings, wall prep, lead paint removal, sealing, staining.",
    "flooring": "Flooring: carpet, vinyl tile, floor replacement, hardwood, epoxy floor coating, floor repair.",
    "drywall": "Drywall and insulation: drywall install and repair, ceiling tiles, wall framing, insulation.",
    "concrete": "Concrete and paving: concrete repair, asphalt paving, sidewalks, parking lots, curbs, road repair, sealcoating.",
    "building": "Building and repairs: building renovation, construction, facility repairs, remodeling, demolition, doors, windows.",
    "landscaping": "Lawn care and landscaping: mowing, grounds maintenance, tree trimming, planting, irrigation, mulch.",
    "janitorial": "Cleaning and janitorial: custodial services, office cleaning, floor care, restroom cleaning, trash pickup inside buildings.",
    "building-services": "Snow removal and building services: snow plowing, ice control, facility support services, building operations.",
    "pest-control": "Pest control: insects, rodents, termites, bird control, extermination, integrated pest management.",
    "security": "Security guards: guard services, access control, patrols, security officers, gate guards.",
    "waste": "Trash and waste removal: garbage collection, dumpsters, recycling, hazardous waste disposal, debris hauling.",
    "trucking": "Moving and trucking: freight hauling, moving services, relocation, delivery, transport of furniture and equipment.",
    "it": "IT and computer help: software, network support, computer systems, help desk, cybersecurity, IT services.",
    "engineering": "Engineering: design services, architect and engineering studies, surveys, inspections, structural and civil engineering.",
    "office-supplies": "Office supplies: paper, toner, pens, office products, furniture, supplies delivery.",
    "food": "Food and catering: meals, catering, food service, dining hall, cafeteria, food delivery.",
}


def trade_vectors_path():
    return Path(settings.BASE_DIR) / "data" / "trade_vectors.json"


def job_text(contract):
    """What the model reads for one job: the title first, then the summary, then the posting."""
    parts = [contract.display_title, contract.title, contract.trade_name or ""]
    summary = getattr(contract, "summary", None)
    if summary:
        parts += [summary.job, summary.summary]
    parts.append(contract.description_text or "")
    text = " ".join(" ".join(p.split()) for p in parts if p)
    return text[:MAX_CHARS]


def to_bytes(vector):
    return np.asarray(vector, dtype=np.float32).tobytes()


def from_bytes(data):
    return np.frombuffer(bytes(data), dtype=np.float32) if data else None


def unit(vector):
    norm = np.linalg.norm(vector)
    return vector / norm if norm else vector


@lru_cache(maxsize=1)
def load_trade_vectors():
    """{trade key: vector}. Empty if embed_jobs hasn't been run yet."""
    path = trade_vectors_path()
    if not path.exists():
        return {}
    saved = json.loads(path.read_text())
    return {key: np.asarray(v, dtype=np.float32) for key, v in saved["vectors"].items()}


def profile_vectors(profile):
    """One row per trade in the profile, or None if there aren't any.

    A job is compared with each trade and keeps its best score. An average of "Roofing" and "Painting"
    would be a blurry "repairs" vector that matches cleaning and fence jobs.
    """
    vectors = load_trade_vectors()
    picked = [vectors[t] for t in profile.trades if t in vectors]
    return np.stack(picked) if picked else None


def model_is_installed():
    from importlib.util import find_spec
    return find_spec("sentence_transformers") is not None


def load_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME)
