from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from contracts.models import Contract
from core.limits import used_up, visitor_ip

from .ai import summarize

# AI summaries per visitor per hour, and for the whole site per day (so many visitors together
# can't use up the Groq key). Past either limit, visitors get the simple summary instead.
HOURLY_LIMIT = 20
DAILY_SITE_LIMIT = 500


def over_limit(request):
    if used_up(f"summary-uses-{visitor_ip(request)}", HOURLY_LIMIT, 60 * 60):
        return True
    return used_up(f"summary-uses-site-{timezone.localdate()}", DAILY_SITE_LIMIT, 24 * 60 * 60)


@require_POST
def make_summary(request, notice_id):
    """Make a summary if there isn't one yet. Returns the summary box HTML."""
    contract = get_object_or_404(Contract, notice_id=notice_id)
    summary = getattr(contract, "summary", None)
    limited = False
    if summary is None or (summary.source == "simple" and request.POST.get("retry")):
        limited = over_limit(request)
        summary = summarize(contract, use_ai=not limited, allow_fetch=True)
    return render(request, "summaries/summary_box.html", {"contract": contract, "summary": summary, "limited": limited})
