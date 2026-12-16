# LEARN.md: how JobPilot works, module by module

Written so you can explain and defend every part in an interview. Each section covers **what it does**, **how**,
**why it's built this way**, and **questions you might be asked**.

---

## 0. The big picture (say this first)

> "JobPilot is a single-user web app. A FastAPI backend pulls jobs from nine public APIs, filters them to India-eligible
> internships and entry roles, deduplicates them and stores them in SQLite with text embeddings. The front end is a
> chat-style PWA in plain JavaScript. When I search, the backend parses my message into filters, ranks jobs by an
> explainable match score against my resume, and shows the reasons and missing skills. The LLM is optional; every core
> feature has a deterministic fallback."

Request flow for one chat message:
```
app.js send() → POST /api/chat → routers/chat.py → chat.respond()
   → parse() (intent + filters) → search(): load active jobs, hard-filter,
     matching.score() each + query relevance → sort → top 8 → JSON → job cards
```

Key principles you can name:
1. **Graceful degradation**: missing key → mock mode or skip, never crash (`llm.provider()`, `Source.enabled()`).
2. **Explainability**: every score has reason strings; extraction is rule-based first.
3. **Truthfulness**: LLM output is accepted only if it can be found in the user's own text.
4. **Politeness to APIs**: cache, rate limits, attribution (`sources/base.py`).

---

## 1. `app/config.py`: settings
- Reads `.env` with `python-dotenv` into a `Settings` dataclass. Each field uses `default_factory`, so `config.reload()`
  can rebuild it in tests after changing env vars.
- **Why not hard-code?** Secrets must never be committed, so they live in `.env`, which is in `.gitignore`.
- *Q: How do tests avoid touching your real data?* `tests/conftest.py` points `JOBPILOT_DATA_DIR` at a temp folder,
  forces offline + mock mode, and reloads config for every test.

## 2. `app/db.py`: SQLite without an ORM
- One schema string, `CREATE TABLE IF NOT EXISTS`, run at startup. Tables: `profile`, `jobs`, `http_cache`,
  `source_runs`, `applications`, `events`, `contacts`, `chat`.
- `get()` is a context manager: open → yield → commit → close. WAL mode lets the reader (web request) and the writer (refresh) overlap.
- `jobs.dedupe_key` is `UNIQUE`, so the database itself enforces "one row per opening".
- **Why SQLite?** Single user, zero setup, one file to back up. **Why no ORM?** Fewer abstractions to explain; the SQL is visible.
- *Q: SQL injection?* All values go through `?` placeholders. Column names in dynamic UPDATEs come only from
  whitelists (`tracker.EDITABLE`, `contacts.FIELDS`), never from user input.
- *Q: What would change for multiple users?* Add a `users` table with a `user_id` foreign key on every table, auth
  (sessions or JWT), and probably Postgres plus a background job queue for refreshes.

## 3. `app/resume.py` + `app/profile.py`: resume → profile
- **Text extraction**: `pdfplumber` (keeps layout better); if it yields <30 characters, fall back to `pypdf`.
  `(cid:127)` glyph artifacts are mapped to bullets.
- **Parsing**: regexes for email, Indian phone (`[6-9]\d{9}` with optional +91), links, CGPA, year ranges, degree and branch.
  Sections are split by recognised headings ("Education", "Projects", ...). Bullet lines are grouped into items.
- **Skills** come from `skills.py` (below), first from the Skills section, then from anywhere in the resume.
- **Optional LLM refinement** (`profile._llm_refine`): its JSON is type-checked against the default profile, and any skill
  the LLM proposes is kept only if that word appears in the resume text.
- **Merge rule** (`merge_into`): resume values fill only empty fields, and lists are unioned. Re-uploading never overwrites your edits.
- Upload safety: 5 MB cap, `%PDF` magic-bytes check, always saved as `data/uploads/resume.pdf` (the client's filename is
  never used as a path).
- *Q: Why not just send the PDF to an LLM?* It costs money, needs a key, can hallucinate, and isn't reproducible. Regex
  handles 80% deterministically, and the user edits the rest.

## 4. `app/skills.py`: skill dictionary
- ~80 canonical skills, each with aliases (`"React": ["react", "reactjs", "react.js"]`) compiled into one regex per skill.
- Plain aliases get custom boundaries `(?<![\w+#.])alias(?![\w+#])`, so `Java` doesn't match inside `JavaScript` and `C++` works.
- Ambiguous words have context rules: `Go` only counts when followed by a comma, "and", "developer", etc.
- `normalize()` maps typed skills to canonical names ("kubernetes" → "Kubernetes").
- *Q: Why a dictionary when you have embeddings?* "You have 3 of 5 required skills; missing Docker" needs exact,
  explainable matches. Embeddings can't tell you which word is missing.

## 5. `app/sources/`: nine job sources
**`base.py`** is the shared plumbing:
- `fetch_json()`: cache lookup → per-host rate limit → request with a descriptive User-Agent → retry on 429/5xx with
  exponential backoff, honouring `Retry-After` → store in cache.
- The cache key is the SHA-256 of method + URL + body. API keys inside the URL are hashed, never stored in clear text.
- `_wait_turn()` uses a lock plus a "next allowed time" per host, so parallel threads still respect the spacing.
- `Source.run()`: in offline mode read `app/sample_data/<name>.json`, otherwise check `enabled()` (e.g. key present),
  fetch, then `normalize()` every item, so one malformed item can't kill the whole source.

**`ats.py`** covers Greenhouse, Lever, Ashby and SmartRecruiters. Each defines `board_url(token)`, `items(payload)` and `normalize()`.
The list of companies comes from `companies.yaml`.

**`aggregators.py`** covers Adzuna and Jooble (need keys) and Remotive, Jobicy and Himalayas (keyless, with documented usage limits).

- *Q: Why a class per source?* Each API has a different shape, but the pipeline only needs one common shape
  (the `job()` dict). This is the **adapter pattern**: adding a source means one class and one sample file.
- *Q: How do you respect rate limits?* Cache TTL per source (e.g. Remotive 12 h → at most 4 calls a day), a minimum interval
  per host, and backoff on 429.
- *Q: How did you verify the companies?* `scripts/verify_companies.py` calls each board, counts India-located jobs and
  writes `verified/note/checked` back to the YAML. All 60 current entries passed. SmartRecruiters returns 200 even for unknown
  companies, which is why "reachable" alone isn't enough.

## 6. `app/filters.py`: India + level
- `india_eligible(location, remote, regions)`: true if the location names an Indian city or state (word-boundary regex,
  "Indiana" excluded), or if the job is remote with no restriction or a restriction mentioning India/APAC/Asia/worldwide.
- `level(title, hint, description)` returns `intern | entry | senior | unknown`, checked in this order:
  title intern words → forced-entry titles (APM) → senior words → entry words → source hint → description
  ("0–2 years", "freshers", "2026 batch") → minimum years ≥3 means senior.
- Only `intern` and `entry` are kept. `unknown` is dropped: **precision over recall**, because a fresher's feed full of
  "5+ years" roles is worse than missing a few.
- *Q: A real bug you found?* Yes. On live data, SmartRecruiters employers tagged managers as `entry_level`, so that source
  now trusts only its `internship` label (see NOTES.md).

## 7. `app/dedupe.py`: one opening, one card
- Key = normalised company (drop "Pvt Ltd", "Technologies", ...) + **sorted set of title tokens** (so
  "SWE Intern - Backend" = "Software Engineer Intern (Backend)") + city (Bangalore → bengaluru).
- When two sources collide, the lower priority number wins (ATS 0 < shared 1 < aggregators 2 < Jooble 3). The loser's name
  goes into `also_on`, and a missing deadline or salary is copied over.
- It works in memory within one fetch and in the database across runs (`ingest.store()` upserts by key).
- *Q: Why prefer the ATS?* It's first-party: an accurate description, a direct apply link and no expired reposts.

## 8. `app/ingest.py`: the pipeline
- Runs all sources in a `ThreadPoolExecutor`. The work is network-bound, so threads are fine despite the GIL.
- For each job: keep it if `filters.keep()` passes, then `dedupe` the batch and `store()`, which also computes skills and the embedding.
- Records each source's status in `source_runs` (ok / cached / skipped / error) for the UI.
- Marks jobs not seen for 30 days inactive. `reembed_if_needed()` recomputes vectors if the embedding backend changed.
- *Q: Why store embeddings in SQLite?* With a few thousand rows, computing cosine in numpy is instant. A vector DB would be overkill.

## 9. `app/embeddings.py`: semantic similarity
- **sentence-transformers** `all-MiniLM-L6-v2`: 384-dimensional sentence vectors, runs locally on CPU, nothing leaves the machine.
- **Lite fallback**: hashed bag-of-words. Unigrams and bigrams → MD5 hash → one of 1024 buckets, with a random sign
  (the "hashing trick"), sublinear TF `1 + log(count)`, then L2-normalised.
- Vectors are normalised, so cosine similarity is just a dot product.
- *Q: Why have a fallback at all?* PyTorch is ~1 GB, and the app must run on any laptop and in CI. The fallback keeps every
  feature working, and the README explains how to upgrade.
- *Q: What's the hashing trick?* It maps unlimited vocabulary into a fixed-size vector without storing a vocabulary. The
  random sign makes collisions cancel out on average.

## 10. `app/matching.py`: the match score
```
score = 40·skills + 25·semantic + 10·role + 10·level + 10·location + 5·recency     (0–100)
```
- **skills** = matched / (mentioned + 1.5). The +1.5 is a smoothing prior: a posting that names one skill you have scores
  0.4, not 1.0. If a posting names no skills, this component is 0.2.
- **semantic** = cosine(profile, job) rescaled to 0–1 using backend-specific bounds (MiniLM and lite have different ranges).
- **role** = does the job title share a meaningful word (with synonyms: SDE ↔ software engineer) with your target roles?
- **level**, **location** and **recency** are simple rules.
- Every component appends a human-readable reason. Missing skills are listed explicitly; soft skills are never "missing".
- The profile vector is cached and invalidated when the profile is saved.
- *Q: How did you pick the weights?* Skills dominate because they're the most concrete signal. The weights were tuned on real
  data: an HR internship was outranking SDE roles, which led to the role component and the smoothing prior. That's a good
  story to tell.
- *Q: How would you improve it?* Learn the weights from my own outcomes (applied/interview) with logistic regression once I have data.

## 11. `app/share.py`: "Share to JobPilot"
- **Input is only the text you paste or share.** There's no scraping, which keeps LinkedIn/X terms intact.
- Extraction: emails, phones, URLs (profile vs apply link), then role / company / contact-name regex families, stipend,
  cities, and a deadline found **after a cue word** ("last date", "apply by", "closes", "till").
- Dates: `31st December 2026`, `Dec 20`, `20/12/2026` (read as **day/month**, the Indian convention), ISO. With no year,
  a date more than 7 days in the past rolls over to next year ("20 Jan" written in December means January).
- If a company can't be found, use the email domain when it isn't Gmail/Yahoo/etc.
- **LLM check** (`_appears`): ≥70% of the words of an LLM value must occur in the post, or it's rejected. A test feeds an
  invented role ("Quantum Wizard") and asserts it's dropped.
- Saving creates a job (source `share`, deduped like any other), a tracker entry and a contact.
- *Q: Why regex instead of NER?* No model download, predictable, unit-testable on real post formats (LinkedIn,
  WhatsApp, tweet), and the user reviews the fields anyway.

## 12. `app/chat.py`: chat search
- `parse()` turns a message into intent (refresh / tracker / help / search) and filters: level, remote, city (with aliases),
  company (any stored company name found in the message), skills, recency, plus leftover keywords and synonyms.
- `search()` hard-filters first, then ranks by `0.55·match + 0.45·relevance`, where
  relevance = 0.4·query embedding + 0.35·keyword hits (title counts double) + 0.25·skill overlap.
  Jobs with zero keyword, skill or semantic relevance are dropped.
- Generic queries ("matches for me") rank by match score alone.
- The LLM only writes an optional two-sentence summary, using just the returned jobs.
- *Q: Why not let an LLM do the search?* Hallucinated jobs would be fatal. Retrieval stays deterministic over real
  stored rows, and the LLM only phrases the answer. This is the "retrieval first, generation second" idea behind RAG.

## 13. `app/tracker.py` + `app/contacts.py`
- State machine: `saved → applied → oa → interview → offer`, `rejected` from anywhere.
- Rules: entering an active stage stamps `applied_at` and sets `follow_up_at = today + 7`. "Followed up" adds another 7 days.
  Offer or rejected clears the follow-up. Every change writes an `events` row (an audit trail).
- `reminders()`: deadlines within 3 days (or missed in the last 2) for *saved* items, plus follow-ups due.
- `today()` is a function so tests can freeze time (`monkeypatch`).
- Contacts are deduplicated by email or profile URL.
- *Q: Why store dates as ISO strings?* They sort lexicographically, so `BETWEEN` and `<=` comparisons in SQL just work.

## 14. `app/llm.py`: provider abstraction
- `LLM_PROVIDER` selects mock / anthropic / openai / groq / gemini / ollama. A missing key falls back to mock.
- Anthropic uses the official `anthropic` SDK (default model `claude-opus-5-5`, low effort for short extraction, with the
  server-side refusal fallback enabled). The others are plain HTTPS calls with `httpx`.
- Any exception (network, bad key, rate limit) is logged and returns `None`, and callers fall back to rules.
- `extract_json()` finds the first `{...}` block in the reply, which copes with models that wrap JSON in prose or code fences.
- The system prompt `GUARD` says: use only the given text, never invent facts.

## 15. Routers and `app/main.py`
- Each router is a thin HTTP layer: Pydantic models validate input (e.g. `ShareIn.text` length limits) and the logic lives
  in plain modules, which are easier to test.
- `lifespan` initialises the database and re-embeds if needed. `/sw.js` and `/manifest.webmanifest` are served from the root
  so the service worker's scope covers the whole app. `/share-target` receives Android shares.
- Binds to `127.0.0.1` by default because there is no authentication.

## 16. Front end: `static/`
- **No framework, no build step**: `app.js` (~400 lines) uses small helpers (`api()`, `esc()`, `modal()`).
- **XSS safety**: every value from the server goes through `esc()` before being put into HTML.
- **Mobile first**: bottom tab bar, safe-area insets for notched phones; at ≥900 px the tabs become a side rail.
- **PWA**: `manifest.webmanifest` (name, icons, `display: standalone`, `share_target`) plus `sw.js`, which pre-caches the shell,
  goes network-first for pages with a cache fallback, and never caches `/api/` (data must be fresh).
- *Q: What makes it installable?* HTTPS (or localhost), a manifest with 192/512 px icons, and a service worker with a fetch handler.

## 17. Tests (`tests/`, 55 tests, ~2 s)
- Offline sample payloads in each API's **real response format**, so the normalisers are tested on realistic data.
- Coverage: resume parsing on a generated PDF, skill boundaries, India and level filters, dedupe, every source's
  normaliser, HTTP cache behaviour (with a fake `httpx`), the full refresh pipeline, share extraction on three post styles,
  LLM-hallucination rejection, match-score properties, chat filters, tracker date rules with frozen time, and API endpoints
  through FastAPI's `TestClient`.
- *Q: How do you test code that calls external APIs?* Offline mode plus monkeypatching `httpx.request`. The live check is a
  separate script (`verify_companies.py`), not a unit test, so the tests stay fast and deterministic.

---

# Phase 2 modules

## 18. `app/truthguard.py`: never invent facts
- `violations(new, source)` finds tokens in the new text that the source doesn't support: numbers (stops "improved
  speed by 40%"), known skill names (stops "Kubernetes"), and capitalised words that aren't common English (stops new
  company names). `safe()` returns the new text only if nothing is flagged, otherwise the fallback.
- *Q: Why not just tell the LLM "don't lie"?* Prompts are hints, not guarantees. A check you can verify in code works with
  any provider, including mock mode, and it can be unit tested.

## 19. `app/tailor.py`: truthful resume tailoring
- Steps: get the job's skills → move matching skills to the front → sort projects/experience by overlap with the job →
  build a summary from profile facts → optional LLM polish passed through truthguard → store a `resume_versions` row.
- Output: list of changes, missing skills (shown as gaps, never added), rejected rewrites, a `difflib.ndiff` diff and a
  reportlab PDF.
- *Q: Why store versions?* So stats can answer "does the tailored resume get more replies than the base one?"

## 20. `app/drafts.py` + `app/gmail.py`: emails
- Drafts are rows with a status (draft → sent/simulated). They can be edited only before sending.
  The 10-a-day cap is checked in `send()`, on the server, so the UI can't get around it.
- Gmail: OAuth 2.0 authorization-code flow, `gmail.send` scope, `state` checked against the stored value, refresh token
  stored locally. Each send swaps the refresh token for a short-lived access token and POSTs a base64url MIME message
  to `users/me/messages/send`.
- With no Gmail connected, the same MIME message goes to `data/outbox/*.eml`, so the feature works and can be tested offline.
- Sending updates the application: saved → applied, records which resume version was used, and schedules the 7-day
  follow-up through the tracker rules from phase 1.

## 21. `app/autoapply.py`: "apply to my top 5"
- `candidates()`: applications still at *saved*, deadline not passed, match score ≥ min, sorted by score.
- For each one, `run()` tailors the resume and then picks a channel:
  - **email**: the job or its contact has an address → a draft is created, and it is sent right away only if auto-send
    is on (respecting the daily cap).
  - **portal**: an application kit (PDF link, answers such as why-this-company, skills, links, notice period, apply URL)
    is stored as JSON in `applications.kit`.
- *Q: Why not submit to Greenhouse/Lever forms automatically?* Their submit APIs need the employer's key, bots break the
  sites' terms and trip CAPTCHAs, and a wrong auto-filled form hurts the candidate. Being human-in-the-loop is a feature.

## 22. `app/prep.py`: Prep tab
- Interview topics: a fixed syllabus for each track, with the track found from the role title by keyword.
- DSA log: (date, problem, topic, difficulty). The streak is the run of consecutive days ending today or yesterday.
- Campus drives: the eligibility check compares CGPA and branch (with aliases). Reminders cover drives within 3 days.

## 23. `app/stats.py`: what is working
- Funnel counts. "Sent" = past saved. "Reply" = status OA/interview/offer/rejected, or `replied_at` set.
- Grouped by source and by resume version, and as weekly counts for 8 weeks. Flags `small_sample` when fewer than 5 sent.
- *Q: Why is a rejection a "reply"?* The question is whether the application got a human response. Silence is the failure mode.

## 24. Phase 2 HTTP + UI
- `app/routers/phase2.py`: `/api/resume/*`, `/api/drafts*`, `/api/gmail/*`, `/api/settings`, `/api/autoapply`,
  `/api/prep*`, `/api/stats`.
- `static/phase2.js`: tailor modal with diff, kit modal with copy buttons, draft modal, stats panel, auto-apply/Gmail
  card in Profile, and the Prep panes. It hooks into `app.js` through a few small functions (`appExtraButtons`, `appExtraClick`).
- Tests: `tests/test_phase2.py` checks truthguard, fabricated rewrites being rejected, simulated send (with a PDF part in the
  `.eml`), the daily cap, the OAuth scope and state, autoapply channels and no duplicates, prep, stats and DB migration.

---

## Likely "why" questions, short answers
| Question | Answer |
|---|---|
| Why FastAPI? | Type-hinted, automatic validation and `/docs`, async-ready, minimal boilerplate. |
| Why not React? | Five screens don't need a build chain. Vanilla JS loads instantly and I understand every line. |
| Biggest challenge? | Precision of the level filter and ranking on *real* data. Fixed with source-specific trust rules, a role-fit signal and a smoothed skill score. |
| How is it ethical/legal? | Only official public APIs, rate-limited and cached, with attribution. No scraping of LinkedIn/X; those posts come only from the user's own paste or share. |
| What if an API changes? | That adapter's normaliser fails per item, the source reports `error` in the UI, and the other sources keep working. |
| Can it auto-apply? | Yes for email applications (opt-in auto-send, 10/day cap). For portals it prepares a kit and you press Submit: no bots on job sites. |
| How would you scale it? | Postgres + pgvector, a scheduled background worker for refreshes, auth, per-user data. |
