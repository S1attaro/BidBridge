"""Open jobs at a glance: where the work is, and how often people click "Bid on SAM.gov".

The trade and state menus at the top filter the numbers, the charts, and the CSV.
Bid clicks are for the whole site, since a click can be on a job that has closed since.
"""

import csv
from collections import Counter
from datetime import timedelta
from urllib.parse import urlencode

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from contracts import codes
from contracts.filters import filter_contracts, midnight
from contracts.models import BidClick
from core.limits import limit

TOP = 10
CLICK_DAYS = 30


def picked_filters(request):
    """Only the trade and state menus count here. Anything else in the link is ignored."""
    params = {}
    if request.GET.get("trade") in codes.TRADES:
        params["trade"] = request.GET["trade"]
    state = (request.GET.get("state") or "").upper()
    if state in codes.STATES:
        params["state"] = state
    return params


def top(counter, other="Other", count=TOP):
    """Biggest first. Anything past the top few is added up as one "Other" row."""
    items = counter.most_common()
    if len(items) <= count:
        return items
    rest = sum(n for _, n in items[count - 1:])
    return items[:count - 1] + [(other, rest)]


def clicks_per_day(today):
    first = today - timedelta(days=CLICK_DAYS - 1)
    rows = (BidClick.objects.filter(created_at__gte=midnight(-(CLICK_DAYS - 1)))
            .annotate(day=TruncDate("created_at", tzinfo=timezone.get_current_timezone()))
            .values("day").annotate(n=Count("id")))
    by_day = {r["day"]: r["n"] for r in rows}
    days = [first + timedelta(days=i) for i in range(CLICK_DAYS)]
    # f"{d:%b} {d.day}" instead of "%-d", which doesn't work on Windows.
    return [(f"{d:%b} {d.day}", by_day.get(d, 0)) for d in days]


def dashboard(request):
    params = picked_filters(request)
    jobs = list(filter_contracts(params))
    week_end = midnight(8)
    today = timezone.localdate()

    # Jobs with no trade or no state would be the biggest bar and hide the rest, so they get a note instead.
    trades = Counter(c.trade_name for c in jobs if c.trade_name)
    states = Counter(codes.STATE_NAMES.get(c.place_state, c.place_state) for c in jobs if c.place_state)
    agencies = Counter(c.agency.short_name if c.agency else "Agency not listed" for c in jobs)
    no_trade = len(jobs) - sum(trades.values())
    no_state = len(jobs) - sum(states.values())
    clicks = clicks_per_day(today)

    charts = [
        {"id": "trades", "title": "Open jobs by type of work", "kind": "bar", "rows": top(trades, "Other trades", 20),
         "note": f"{no_trade:,} more aren't one of the trades BidBridge lists, like research or consulting." if no_trade else ""},
        {"id": "states", "title": "Open jobs by state (top 10)", "kind": "bar", "rows": top(states, "Other states"),
         "note": f"{no_state:,} more don't list a place. Many are remote work." if no_state else ""},
        {"id": "agencies", "title": "Top agencies", "kind": "bar", "rows": top(agencies, "Other agencies")},
        {"id": "clicks", "title": f"Bid clicks per day (last {CLICK_DAYS} days)", "kind": "line", "rows": clicks},
    ]
    context = {
        "params": params,
        "csv_url": reverse("dashboard:csv") + ("?" + urlencode(params) if params else ""),
        "trade_choices": codes.TRADE_CHOICES,
        "state_choices": codes.STATE_CHOICES,
        "open_count": len(jobs),
        "this_week": sum(1 for c in jobs if c.due_date < week_end),
        "small_biz": sum(1 for c in jobs if codes.set_aside_group(c.set_aside) == "small"),
        "clicks_week": sum(n for _, n in clicks[-7:]),
        "clicks_total": sum(n for _, n in clicks),
        "charts": charts,
        "chart_data": {c["id"]: {"kind": c["kind"], "labels": [r[0] for r in c["rows"]],
                                 "values": [r[1] for r in c["rows"]]} for c in charts},
    }
    return render(request, "dashboard/dashboard.html", context)


def safe_cell(value):
    """Spreadsheets run cells that start with = + - or @ as formulas. Titles come from outside, so stop that."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@limit("csv", 20, 60 * 60, methods=("GET",))
def jobs_csv(request):
    params = picked_filters(request)
    response = HttpResponse(content_type="text/csv")
    name = "-".join(["bidbridge-jobs", *params.values(), timezone.localdate().isoformat()])
    response["Content-Disposition"] = f'attachment; filename="{name}.csv"'
    writer = csv.writer(response)
    writer.writerow(["Title", "Full title", "Type of work", "Agency", "City", "State", "Who can bid",
                     "Due date", "Days left", "SAM.gov link", "Job number"])
    for c in filter_contracts(params):
        due = timezone.localtime(c.due_date).strftime("%Y-%m-%d %H:%M") if c.due_date else ""
        writer.writerow([safe_cell(v) for v in [
            c.display_title, c.title, c.trade_name or "Other", c.agency.short_name if c.agency else "",
            codes.nice_case(c.place_city), c.place_state, c.set_aside_name, due, c.days_left,
            c.bid_url, c.solicitation_number or c.notice_id,
        ]])
    return response
