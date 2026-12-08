"""What a tradesperson needs to know before going after a job.

1. Stage: is the agency taking bids yet? Only "Solicitation" notices take bids.
   "Sources Sought" asks who could do the work. "Presolicitation" says bids open later.
2. Job size: construction postings often say "magnitude between $1,000,000 and $5,000,000".
3. Checklist: things the posting mentions that take time to line up (bonds, site visit, and so on).

Everything here comes from SAM.gov fields and the posting text. Nothing is guessed.
"""

import re

from . import codes

OPEN = {
    "key": "open", "tag": "", "button": "Bid on SAM.gov", "short": "Bid", "due_label": "Bids due", "due_short": "Due", "banner": "",
    "note": "Opens the official posting. You send your bid on SAM.gov.",
}
SOURCES_SOUGHT = {
    "key": "sources", "tag": "Not taking bids yet", "button": "Reply on SAM.gov", "short": "Reply",
    "due_label": "Reply by", "due_short": "Reply by",
    "banner": "The agency wants to know which businesses could do this work. "
              "If you can, send a short reply about your business by the date below. Replies help the "
              "agency decide if the job is set aside for small businesses.",
    "note": "Opens the official posting. It says how to reply.",
}
PRESOLICITATION = {
    "key": "soon", "tag": "Bids open later", "button": "View on SAM.gov", "short": "View",
    "due_label": "Date listed", "due_short": "Date listed",
    "banner": "This is an early notice. The posting where you send your bid comes later. "
              "Save this job to keep an eye on it.",
    "note": "Opens the official posting. You can't bid on it yet.",
}
STAGES = {
    "Solicitation": OPEN,
    "Combined Synopsis/Solicitation": OPEN,
    "Sources Sought": SOURCES_SOUGHT,
    "Presolicitation": PRESOLICITATION,
}
# Notice types that take bids. Used by the "Only jobs I can bid on" switch.
TAKING_BIDS = [name for name, stage in STAGES.items() if stage is OPEN]


def stage(contract):
    return STAGES.get(contract.notice_type, OPEN)


# ---------- job size ----------

MONEY = r"\$\s?([\d,]+(?:\.\d+)?)\s*(million|thousand|m\b|k\b)?"
SIZE_RANGE = re.compile(r"magnitude[^.$]{0,80}?between\s*" + MONEY + r"\s*(?:and|to|-)\s*" + MONEY, re.I)
SIZE_UNDER = re.compile(r"magnitude[^.$]{0,80}?(?:less than|under|below|not (?:to )?exceed)\s*" + MONEY, re.I)


def dollars(number, unit):
    # "$100,000,000.004" happens when a footnote number runs into the price. Keep two decimals at most.
    number = re.sub(r"(\.\d{2})\d+$", r"\1", number.replace(",", ""))
    try:
        value = float(number)
    except ValueError:
        return None
    unit = (unit or "").lower()
    if unit in ("million", "m"):
        value *= 1_000_000
    elif unit in ("thousand", "k"):
        value *= 1_000
    return value


def short_money(value):
    if value >= 1_000_000:
        text = f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"${text}M"
    if value >= 1_000:
        return f"${value / 1_000:.0f}K"
    return f"${value:.0f}"


def job_size(text):
    """Like "$1M to $5M" or "Under $25K", from the posting's own words. Empty if it doesn't say."""
    text = text or ""
    found = SIZE_RANGE.search(text)
    if found:
        low, high = dollars(found.group(1), found.group(2)), dollars(found.group(3), found.group(4))
        if low and high and low < high:
            return f"{short_money(low)} to {short_money(high)}"
    found = SIZE_UNDER.search(text)
    if found:
        top = dollars(found.group(1), found.group(2))
        if top:
            return f"Under {short_money(top)}"
    return ""


# ---------- checklist ----------

# (icon, title, what it means, words in the posting that show it)
MENTIONS = [
    ("map-pin", "Site visit", "A visit to see the site before you bid. The posting has the date and how to sign up.",
     r"site[- ]visits? (?:will|is|are|has|have|shall|date|attendees|sign)|organized site[- ]visit"
     r"|pre-?bid (?:conference|meeting|site|walk)|site walk|job walk"),
    ("shield-check", "Bid bond", "A guarantee from a surety company that you send with your bid, often 20% of your price. "
                 "Line it up early.",
     r"bid (?:bond|guarantee)"),
    ("shield-check", "Performance and payment bonds", "Needed if you win, usually for the full contract price. "
                                      "Check that your surety company can cover a job this size.",
     r"performance (?:and payment )?bonds?|payment bonds?|miller act"),
    ("banknote", "Set wage rates", "You must pay workers at least the wage rates listed in the posting "
                       "(Davis-Bacon or Service Contract Act).",
     r"wage determination|davis[- ]bacon|service contract (?:act|labor standards)"),
    ("id-card", "Licenses", "You or your workers need the right state or trade license.",
     r"(?:contractor|trade|state|professional|business)(?:'s|s)? licen|licensed (?:contractor|electrician"
     r"|plumber|engineer|architect|professional|in the state)"),
    ("lock-keyhole", "Security clearance", "Workers need a security clearance or a background check to get on site.",
     r"security clearance|facility (?:security )?clearance|background (?:check|investigation)"),
    ("hard-hat", "Safety rules", "The posting names safety rules to follow (OSHA or the Army Corps safety manual, "
                     "EM 385-1-1). Some also ask about your safety record.",
     r"\bosha\b|em ?385|accident prevention plan"),
]
MENTIONS = [(icon, title, note, re.compile(words, re.I)) for icon, title, note, words in MENTIONS]


def item(icon, title, note):
    return {"icon": icon, "title": title, "note": note}


def checklist(contract):
    """What to line up, as dicts with icon, title, and note. Rules first, then things the posting mentions."""
    items = []
    if stage(contract) is OPEN:
        items.append(item("clipboard-check", "SAM.gov registration",
                          "Your business needs an active SAM.gov registration to bid. "
                          "It's free, but it can take a few weeks, so start early."))
    group = codes.set_aside_group(contract.set_aside)
    if group == "small":
        items.append(item("badge-check", "Small businesses only",
                          "Your business must count as small for this type of work. Your SAM.gov registration shows this."))
    elif group not in (None, "none"):
        who = codes.set_aside_who(contract.set_aside)
        items.append(item("badge-check", f"{codes.set_aside_name(contract.set_aside)} only",
                          f"Only {who} can bid. Your certification must be active when you bid."))
    text = contract.description_text or ""
    items += [item(icon, title, note) for icon, title, note, words in MENTIONS if words.search(text)]
    return items
