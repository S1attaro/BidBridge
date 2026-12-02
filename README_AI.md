# BidBridge AI

How the AI parts of BidBridge work, how well they do (section 3), what they cost (section 4), how the site
would grow to 10,000 users (section 5), and security (section 6).

## Overview

| Feature | Method | Where |
|---|---|---|
| Plain summaries | LLM (`openai/gpt-oss-20b` on Groq) | `summaries/ai.py` |
| My matches | Hard filters, MiniLM + TF-IDF similarity, rule bonuses | `matches/matching.py` |
| Job vectors | `sentence-transformers/all-MiniLM-L6-v2`, run on the server's CPU | `contracts/embeddings.py`, `embed_jobs` |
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

- 20 AI summaries per hour per visitor, and 500 a day for the whole site. After that, visitors get the
  simple summary.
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

- The model runs on the Azure server's CPU (no GPU) as part of the 8 AM refresh. `embed_jobs` makes the job
  and trade vectors, and the refresh runs it for new jobs. Trade vectors are saved in `data/trade_vectors.json`.
- Web pages only do the cosine math with NumPy (about 30 ms for a 4-state profile, 0.5 s for all states).
- `pip install -r requirements-embed.txt` is only needed on the computer that makes the vectors.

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
- "Janitorial Services, Lincoln, IL" matched plumbing, heating, and cooling (MiniLM 0.42). The posting is
  one line, so the model mostly sees the title, and cleaning sits close to other building work.
- "Preventative Maintenance and Repair" scores 0.41 to 0.50 for roofing, lawn care, and other trades. A
  vague title with little posting text looks like every trade a little.

## 3. Evaluation (Dec 1)

All numbers come from a copy of the live database on Dec 1 (about 2,300 open jobs). I labeled the results by
hand by reading each job's title and posting.

### 3.1 Summaries: 5 test postings

Each summary gets up to 10 points:

- Right job: 2
- Right "who can bid": 2
- No made-up facts: 2
- Useful details, like requirements and dates: 2
- Reading level: 2 at grade 7 or below, 1 from grade 7 to 9, 0 above 9

Speed is the time for the Groq call, from `AIRequestLog`.

| # | Job | What it should say | What the AI wrote | Grade | Speed | Score |
|---|---|---|---|---|---|---|
| 1 | Repair Building Systems, Peoria, IL | Fix building systems for USDA. Small businesses only. The full list is in the attachments. | All three. No requirements, since the posting has almost none. | 6.2 | 391 ms | 9 |
| 2 | Chiller Compressor Replacement, Hines VA, IL | Replace a chiller compressor. Only service-disabled veteran-owned small businesses. | Right job, but said "veteran-owned or service-disabled", which is wrong. The posting is one line, so there were no details to give. | 7.4 | 327 ms | 6 |
| 3 | Central Utility Building Addition, Fermilab, Batavia, IL | Build an addition and renovate the building. Open to all. Work during the 2028 to 2030 shutdown. Milestone dates. | Right job and 3 correct milestone dates. Gave the shutdown dates as fixed, but the posting says they may change. Didn't say who can bid. | 8.1 | 750 ms | 7 |
| 4 | Water Tower Repairs, Danville VA, IL | Repair and paint 2 water towers. Service-disabled veteran-owned only. 135 days. SAM.gov sign-up. 1-year warranty. | All of it, with 5 correct requirements. | 8.0 | 484 ms | 9 |
| 5 | Hot Sticks and Gloves Testing, Travis AFB, CA | Test safety gloves and hot sticks. Small businesses only. Start within 30 days. 30-day turnaround. Required forms. | All of it, with the 3 required forms. The check dropped the offer due date by mistake (failure case 3). Left out how many gloves (127 pairs). | 7.1 | 708 ms | 8 |
| | **Average** | | | **7.4** | **532 ms** | **7.8** |

All AI summaries so far (Nov 17 to Dec 1):

| Measure | Value |
|---|---|
| Successful Groq calls | 36 |
| Average speed | 482 ms (fastest 233 ms, slowest 1,046 ms) |
| Average tokens | 747 in, 177 out |
| AI summaries saved | 33 |
| Average reading grade | 6.3 (21 of 33 at grade 7 or below) |
| Summaries where the checks dropped something | 2 of 33 |

Due dates and places are never wrong in a summary box, since they come from the SAM.gov fields, not the model.

### 3.2 Matching: 5 test profiles

Each profile is a small business with no other set-asides. For each method I took the top 10 jobs and marked
a job as a fit if a small business in that trade could bid on it as the main contractor.

- **MiniLM + TF-IDF:** what the site uses now.
- **TF-IDF only:** the Nov 18 version.
- **Keyword search:** one word in the browse page search, with the profile's states and "Only jobs I can bid
  on", sorted by due date. This is close to what a contractor does on SAM.gov today.

Each cell is fits in the top 5, then fits in the top 10.

| Profile | Search word | MiniLM + TF-IDF | TF-IDF only | Keyword search |
|---|---|---|---|---|
| Electrical, all states | electrical | 5/5, 8/10 | 5/5, 8/10 | 0/5, 1/10 |
| Cleaning and janitorial, all states | janitorial | 5/5, 10/10 | 5/5, 10/10 | 5/5, 10/10 |
| IT in VA, MD, DC | computer | 5/5, 9/10 | 5/5, 10/10 | 1/5, 2/10 |
| Concrete and paving, all states | concrete | 5/5, 10/10 | 5/5, 10/10 | 2/5, 3/10 |
| Roofing, building, painting in IL, IN, MO, WI, IA, MI, OH, KY | roof | 5/5, 9/9 | 5/5, 7/7 | 1/5, 1/6 |
| **Precision at 5** | | **1.00** | **1.00** | **0.36** |
| **Precision at 10** | | **0.94** (46 of 49) | **0.96** (45 of 47) | **0.37** (17 of 46) |

"9/9" means only 9 jobs matched, and all 9 fit.

What this shows:

- **Both matching methods beat keyword search by a lot** (0.94 vs 0.37 at 10). Keyword search lists the
  soonest due jobs that contain the word anywhere, so the top is often off topic, like "Wire Electrical
  Discharge Machining" for an electrician or office leases for "roof". Janitorial is the one easy case,
  because the word is in almost every cleaning title.
- **MiniLM doesn't make the top 10 more accurate.** The two methods share most of the top 10, because the
  trade code bonus decides most of the order. MiniLM's gain is finding good jobs the codes and words miss:
  2 more fits for the Midwest builder here, and 7 more jobs (6 good) in the before and after table above.
- **Misses:** for electrical, "VTC and A/V Upgrade" and "Fiber Dial Room Refurbishment" are filed under the
  electrical code but are video and phone work. For IT, MiniLM added "IM&T, Program, Resource, Optimization",
  which is program management.
- **Speed:** 40 to 110 ms for 3 to 8 states, and 0.4 to 0.5 s for all states. TF-IDF only takes about the same.

### 3.3 Failure cases

1. **A summary from a one-line posting (Chiller Compressor Replacement).** The posting only says
   "Solicitation 36C25227Q0059 attached." The AI wrote "Only veteran-owned or service-disabled businesses can
   bid." The real rule is service-disabled veteran-owned small businesses only. The page shows the right
   set-aside from SAM.gov, but the summary sentence is wrong. Fix: build the "who can bid" sentence from the
   SAM.gov field, the same way as the place and due date, and tell the model not to write it.
2. **A cleaning job matched to plumbing, heating, and cooling (MiniLM 0.42).** "Janitorial Services, Lincoln,
   IL" has a one-line posting, so MiniLM mostly sees the title, and cleaning sits close to other building
   work. It passed the 0.40 cutoff for HVAC, even though it's much closer to the cleaning trade (0.54). Fix:
   skip a job when its closest trade is one the user didn't pick and it's clearly closer to that trade.
3. **A correct date dropped by the number check (Hot Sticks and Gloves Testing).** The posting says offers
   are due "Dec 01, at 1200". The check dropped the AI's offer due date, most likely because the model wrote
   the time as 12:00, and "12" and "00" aren't numbers in the posting. This fails safe, since a true date is
   hidden and nothing wrong is shown. Fix: turn dates and times into one format before comparing.

### 3.4 Before and after

- **MiniLM matching** (Dec 1): 51 to 58 matches for the same 5 profiles, 6 of the 7 new ones real fits, and
  0 dropped. See the table in section 2.
- **Best trade instead of the average** (Dec 1): stopped "Janitorial Services" from showing up for a
  roofing, building, and painting profile.
- **Groq rate limit** (Nov 18): 20 calls failed with HTTP 429 (too many requests), so those jobs got simple
  summaries. After adding a 3-second wait between calls and one retry after 30 seconds, the 19 jobs were
  redone as AI summaries.

## 4. Cost

### What it costs today

| Part | Cost |
|---|---|
| Azure server (Standard_B2als_v2: 2 vCPUs, 4 GB) | $27.45 a month, about $35 with the disk and IP. Paid from the $100 Azure for Students credit. |
| AI summaries on Groq | $0 on the free plan. The paid price is $0.075 per million tokens in and $0.30 per million out. |
| MiniLM | $0. It runs on the server's CPU during the 8 AM refresh. |
| SAM.gov data | $0 |

### Groq cost per summary

An average summary uses 747 tokens in and 177 out (36 calls in `AIRequestLog`).

- 747 x $0.075 / 1,000,000 = $0.000056
- 177 x $0.30 / 1,000,000 = $0.000053
- **Total: about $0.00011 per summary, or 11 cents per 1,000.**

Each job is summarized once and saved. About 200 to 300 new jobs are posted each weekday, so about 5,000
a month. Summarizing every one would cost about **$0.55 a month**. Summarizing all 2,271 open jobs today
would cost about $0.25.

### Running the model on a local GPU instead

gpt-oss-20b is an open model, so it can run on our own GPU with 16 GB of memory.

| Option | Cost | Time per summary |
|---|---|---|
| **Groq (now)** | $0 on the free plan, about $0.55 a month if paid | **0.48 s** (measured) |
| Buy an RTX 5060 Ti 16 GB for my PC | About $700 to $780 at stores now (list price $429), plus power | About 1.5 to 3 s (estimate) |
| Azure GPU server (NC4as_T4_v3, one 16 GB T4), always on | $0.526 an hour, $384 a month | Slower than Groq (estimate) |
| Same GPU server, on 1 hour a day for the morning batch | About $16 a month | Same |

The time estimate: a 16 GB RTX 4080 runs gpt-oss-20b at about 140 tokens a second, so 177 tokens takes about
1.3 s, plus time to read the prompt. Groq runs it at about 1,000 tokens a second.

**Break even:**

- The always-on GPU server costs as much as about 3.5 million Groq summaries a month ($384 / $0.00011).
- The $700 card costs as much as about 6 million Groq summaries. At 5,000 a month, that would take
  over 100 years.

**Decision: stay on Groq.** A local GPU only makes sense if postings can't leave our own servers, or if Groq
shuts down. The code already works with any OpenAI-style service (`AI_BASE_URL`), so moving to a local
server like Ollama or vLLM would mostly be a settings change.

## 5. Plan for 10,000 users

### Today

One server (2 vCPUs, 4 GB), SQLite, 2 gunicorn workers behind nginx, and 3 user accounts.

### What grows with users

- **AI summaries don't.** Each job is summarized once and saved, so the cost grows with jobs, not users.
  Groq would still be about $0.55 a month.
- **SAM.gov calls don't.** The nightly file covers every job, no matter how many users there are.
- **Matching does.** One profile takes 0.04 to 0.5 s of CPU. Matches are saved and only redone when the
  user saves their profile or opens My matches after 12 hours.
- **Job alerts do.** Every morning, matching runs once for each user with alerts on. For 10,000 users,
  that's about 17 minutes of CPU (0.1 s each, a few states) to 1.4 hours (0.5 s each, all states).

### Changes, in order

1. **PostgreSQL instead of SQLite** (Azure Database for PostgreSQL). SQLite lets only one write happen at a
   time. Django only needs a settings change. Postgres also has automatic daily backups.
2. **Redis for the cache** (Azure Cache for Redis). The rate limits are counted in a database table now,
   so all workers share them, but that adds a database write on each login, API call, and AI summary.
   Redis does the same job in memory.
3. **More web workers.** A bigger server first, then 2 or more servers behind a load balancer. This only
   works after steps 1 and 2, since every server has to share the same data.
4. **A separate worker server for the morning jobs.** The refresh, MiniLM, and alerts move off the web
   server, so the site stays fast while they run.
5. **Faster alerts.** Fit TF-IDF on the job list once each morning instead of once per user, and reuse one
   job list for users with the same trades and states.
6. **Real email** through a sending service. 10,000 alert emails a day is too many for a Gmail account.
7. **Groq paid plan.** The free plan already returned "too many requests" once (Nov 18). Summaries are made
   once per job, so the bill stays small.
8. **A CDN for static files** (CSS, JavaScript, fonts). nginx already tells browsers to keep them for 7 days.

## 6. Security notes

### Already in place

- **HTTPS** with a Let's Encrypt certificate that renews by itself. HTTP redirects to HTTPS. HSTS is on.
- **Cookies** for logins and forms are HTTPS-only. Every form has a CSRF token.
- **Secrets** (secret key, SAM.gov and Groq keys) live in `.env` on the server, readable only by its owner
  (`chmod 600`). They're not in the public repo and were never pasted in a chat.
- **`DEBUG` is off,** so error pages don't show code or settings.
- **Only nginx is public.** gunicorn listens on 127.0.0.1.
- **SSH by key only.** Password login is off (checked with `sshd -T`). Port 22 stays open to every IP so I
  can log in from class or home, so **fail2ban** blocks an IP for 1 hour after 5 failed logins in 10
  minutes. On Dec 1, bots had already tried 74 fake usernames, and every one failed.
- **Passwords** go through Django's 4 checks (length, common passwords, all numbers, too close to the
  username) and are stored hashed.
- **Users only see their own data.** Saved jobs and profiles are filtered by the logged-in user, and tests
  check that one user can't open another's saved job.
- **No raw SQL.** All database access goes through Django, and templates escape what they show.
- **The AI is boxed in.** Emails and phone numbers are removed before a posting goes to Groq. The model can
  only return text, and every number it returns is checked against the posting. Due dates and places never
  come from the model.
- **Rate limits** (`core/limits.py`), counted per visitor IP. nginx sets the IP and visitors can't fake it.
  The counts are kept in a database table, so both gunicorn workers share them.

  | What | Limit | After the limit |
  |---|---|---|
  | Log in (site and admin) | 10 tries per 15 minutes | "Too many tries" page (HTTP 429) |
  | Sign up | 5 per hour | "Too many tries" page |
  | AI summaries | 20 per hour per visitor, 500 per day for the whole site | Simple summary, no AI call |
  | JSON API | 60 per minute | JSON error (HTTP 429) |
  | CSV download | 20 per hour | "Too many tries" page |
  | Save profile / refresh matches | 20 / 10 per hour per user | "Too many tries" page |
  | "Bid on SAM.gov" clicks | Counted once per visitor per job per day | Not counted again |

  Opening a page or form is never counted, only sending it. 10 tests check these limits.
- **CSV download** puts a `'` in front of cells that start with `= + - @`, so spreadsheets won't run them as
  formulas.
- **"Stop these emails"** asks before turning alerts off, so email link scanners can't do it by accident.
- The page can't be shown inside another site's frame (clickjacking header).
- **The server doesn't show its nginx version** to visitors (`server_tokens off`).

### Still open

- **HSTS is set to 1 hour.** Raise it to 1 year once HTTPS has run with no problems.
- **No automatic database backup.** I download it by hand for now. PostgreSQL would fix this (section 5).
- **Password reset doesn't work yet,** since the server can't send email.
- **Normal page views aren't limited.** A flood of page loads could still slow the site. Fix: an nginx
  request limit, or a CDN with a firewall in front of the server.
