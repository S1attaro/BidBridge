# BidBridge AI

How the AI parts of BidBridge work. The evaluation section is filled in for the final.

## Overview

| Feature | Method | Where |
|---|---|---|
| Plain summaries | LLM (`openai/gpt-oss-20b` on Groq) | `summaries/ai.py` |
| My matches | Hard filters, MiniLM + TF-IDF similarity, rule bonuses | `matches/matching.py` |
| Job vectors | `sentence-transformers/all-MiniLM-L6-v2`, run on my PC | `contracts/embeddings.py`, `embed_jobs` |
| Match reasons | Rules (no LLM) | `matches/matching.py` |

## 1. Plain summaries

### Steps

1. **Get the text.** Use the posting text from SAM.gov. If only a link is stored, fetch it with one SAM.gov
   API call, but only when allowed and when more than 2 calls are left for the day.
2. **Clean it.**
   - Remove HTML.
   - Replace emails and phone numbers with `[email]` and `[phone]`, so no contact info is sent to the AI.
   - Keep the first 3,500 characters.
3. **Ask the model.** Send the facts (title, agency, place, trade, who can bid) and the text, with
   `temperature: 0`, JSON mode, and low reasoning effort.
4. **Check every value.**
   - Drop any sentence or item with a number that isn't in the posting.
   - Keep a key date only if its numbers appear in the posting.
   - Due dates and places are never taken from the model. They come from the SAM.gov fields.
5. **Save it.** Each job is summarized once. The page loads the saved copy after that.

### Prompt rules (short version)

- Write for small trade business owners, many of them not native English speakers.
- 5th to 6th grade reading level. Short sentences, common words, no legal words.
- Only use facts from the posting. No phone numbers, emails, or names.
- Reply with one JSON object: `summary`, `job`, `requirements`, `skills`, `key_dates`.

The full prompt is `SYSTEM_PROMPT` in `summaries/ai.py`.

### Fallback

If there's no key, Groq fails, the reply isn't JSON, or the summary fails the checks, a **simple summary** is
built from the SAM.gov fields. For example: "Dept of the Army needs roofing in Peoria, IL. The job is: Roof
Replacement, Building 12. Only small businesses can bid." The page labels it as a basic summary.

### Limits and logging

- 20 AI summaries per hour per visitor. After that, visitors get the simple summary.
- The `summarize` command waits 3 seconds between calls. When Groq is busy, it waits 30 seconds and retries once.
- Every call is saved in `AIRequestLog`: feature, model, tokens in and out, speed in ms, and any error.
- Each summary stores a Flesch-Kincaid reading grade.

### Results so far (Nov 18)

| Measure | Value |
|---|---|
| Successful calls | 35 |
| Average speed | 475 ms |
| Average tokens | 740 in, 174 out |
| Average reading grade (32 AI summaries) | 6.2 |

## 2. My matches

### Steps

1. **Hard filters.** The job is open, it's in one of the user's states, and the user can bid on it. The
   set-aside must fit them (small business, 8(a), HUBZone, veteran-owned, woman-owned).
2. **Similarity.** Two parts, mixed 70/30:
   - **MiniLM (70%).** Each open job has a 384-number vector made from its title, AI summary, and the start
     of the posting. Each trade has a vector made from a short list of its usual work, like "roof repair,
     shingles, gutters". A job is compared with each of the profile's trades, and the best one counts.
   - **TF-IDF (30%).** The profile (trade names and services) against the same job text, with single words
     and two-word phrases. This keeps the words in "Anything else you do?" in play.
   - A job with no vector yet uses TF-IDF only. Each saved match records which method found it.
3. **Score** = 0.6 x similarity, plus these bonuses:
   - +0.30 if the job's industry code matches the user's trade
   - +0.05 if the job is set aside for a group
   - +0.05 if there are 7 or more days to bid
4. **Keep** the top 50 jobs with a score of at least 0.08 that either match the trade code, share words
   with the profile (TF-IDF above 0.05), or look like one of the profile's trades (MiniLM 0.40 or more).
5. **Reason.** One rule-based sentence, like "Your kind of work in Peoria, IL. Only for small businesses.",
   "Needs roofing and gutters, in Illinois. 14 days to bid.", or "Looks like painting work, in Fairchild AFB, WA."

### Where MiniLM runs

- PyTorch is too big for the free host, so the model only runs on my PC. `embed_jobs` makes the job and
  trade vectors, and the daily refresh runs it for new jobs. Trade vectors are saved in `data/trade_vectors.json`.
- The site only does the cosine math with NumPy (about 30 ms for a 4-state profile, 0.5 s for all states).
- `pip install -r requirements-embed.txt` is only needed on the PC that makes the vectors.

### Design choices (Dec 1)

- **Best trade, not the average.** At first a profile's vector was the average of its trades. For "roofing,
  building, painting" that made a blurry "repairs" vector, and "Janitorial Services" showed up. Comparing
  with each trade and keeping the best fixed it.
- **Cutoff 0.40.** Checked by reading the jobs above each cutoff for 6 trades. At 0.35, roofers got
  "Elevator Repair" and "Fence Repair". At 0.45, plumbers lost "HVAC upgrades at VA Loch Raven".

### Before and after (Dec 1, 2,295 open jobs)

Same 5 profiles, small business, no other set-asides.

| Profile | TF-IDF only | MiniLM + TF-IDF | Added | Dropped |
|---|---|---|---|---|
| Roofing, building, painting in IL, IN, MO, WI | 4 | 6 | 2 | 0 |
| Plumbing, heating, and cooling, all states | 20 | 23 | 3 | 0 |
| Roofing, all states | 8 | 8 | 0 | 0 |
| Painting, all states | 5 | 7 | 2 | 0 |
| Lawn care, all states | 14 | 14 | 0 | 0 |
| **Total** | **51** | **58** | **7** | **0** |

6 of the 7 added jobs are real fits, like "HVAC upgrades at VA Loch Raven", "Rental of Temporary HVAC System",
"Central Utility Building Addition and Renovation", and "CGR Interior Painting and Repairs". They were
missed because they're filed under a general building code or don't use the trade's exact words.

**Failure cases found:**
- "Janitorial Services, Lincoln, IL" matched plumbing, heating, and cooling (MiniLM 0.42). The posting
  talks about building systems, so it reads like facility work.
- "Preventative Maintenance and Repair" scores 0.41 to 0.50 for roofing, lawn care, and other trades. A
  vague title with little posting text looks like every trade a little.

## 3. Evaluation (for the final)

- **Matching.** 5 to 10 test profiles, each with hand-labeled top 10 matches. Report precision at 5 and at 10
  for embeddings, TF-IDF, and plain keyword search.

- **Summaries.** 5 test postings scored 1 to 10 for quality, with speed. Also check the right job, place,
  and dates, plus reading level.

- **Failure cases.** At least 2, with what went wrong and what was changed.
- **Cost.** Groq compared with running a model on a local GPU, using the token counts in `AIRequestLog`.
