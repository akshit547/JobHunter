# JobPilot ✈️

A personal, AI-assisted job-search app for an Indian B.Tech student looking for **internships and fresher roles**.
It's a chat-first, dark, installable PWA backed by FastAPI and SQLite, and it runs on your own laptop.

- **Profile**: upload your resume PDF. JobPilot parses it into an editable profile and never invents anything.
- **Jobs from 9 sources**: Greenhouse, Lever, Ashby and SmartRecruiters boards of **60 verified India employers**,
  plus Adzuna, Jooble, Remotive, Jobicy and Himalayas. Results are cached, deduplicated and filtered to India-eligible intern/entry roles.
- **Share to JobPilot**: paste (or share from your phone) any hiring post from LinkedIn, X, WhatsApp or email.
  JobPilot pulls out the role, company, contact and deadline. It doesn't scrape any site.
- **Chat search**: try "backend internships in Pune" or "remote React fresher roles". Each result gets a **match score with
  reasons** and a list of **missing skills**.
- **Tracker**: saved → applied → online test → interview → offer/rejected, with deadline alerts and **7-day follow-ups**.
  A Referrals tab holds contacts.

Works fully offline in **mock mode**. API keys only unlock extra sources and LLM polish.

---

## Run it (one command)

Requirements: Python 3.10+ (tested on 3.13), internet access for the first install.

```bash
./run.sh
```

Then open <http://localhost:8000>.

On the first run this creates `.venv`, installs dependencies, copies `.env.example` → `.env` (mock mode) and starts the server.
Later runs start immediately.

Windows (PowerShell):

```bash
powershell -ExecutionPolicy Bypass -File run.ps1
```

Run the tests:

```bash
./run.sh test
```

Options (environment variables for `run.sh`):

| Variable | Effect |
|---|---|
| `JOBPILOT_LITE=1` | Skip installing sentence-transformers/PyTorch (~1 GB with deps). JobPilot then uses its built-in embedding model. |
| `HOST=0.0.0.0` | Listen on your LAN, e.g. to open it from your phone. The app has no login, so only do this on a network you trust. |

### First five minutes
1. **Profile** tab → *Upload PDF* → check and fix the parsed fields → set target roles and cities → *Save profile*.
2. **Home** → tap **🔄 Refresh jobs**. The first live fetch takes ~30–60 s; later fetches come from cache.
3. Ask: *"matches for me"*, *"data analyst internships in Hyderabad"*, *"jobs at Stripe"*.
4. Tap **Save to tracker** on a card, or paste a hiring post into the chat box.
5. **Applications** tab → change the status to *Applied* and JobPilot schedules a follow-up 7 days later.

### Install as an app (PWA)
- **Desktop Chrome/Edge**: click **Install** in the top bar (or the install icon in the address bar).
- **Android**: browsers only allow installing from `localhost` or HTTPS. Use a private HTTPS tunnel to your laptop, e.g.
  `tailscale serve 8000`, then open that URL in Chrome → *Add to Home screen*. After that, **Share → JobPilot** appears in
  Android's share sheet, and shared text opens straight in the chat.
- **iPhone**: Safari → *Share* → *Add to Home Screen*. iOS doesn't support share targets, so copy the post and paste it into the chat.

---

## Configuration (`.env`)

Everything is optional. A missing key means that feature runs in mock mode or that source is skipped, with the
reason shown in **Profile → Job sources**.

| Key | What it unlocks | How to get it |
|---|---|---|
| `LLM_PROVIDER` | `mock` (default, rule-based), `anthropic`, `openai`, `groq`, `gemini`, `ollama` | – |
| `LLM_MODEL` | Override the provider's default model (anthropic: `claude-opus-5-5`) | – |
| `ANTHROPIC_API_KEY` | Claude for extraction and summaries | Easiest: run `ant auth login` (no key needed in `.env`). Or create a key at console.anthropic.com |
| `OPENAI_API_KEY` / `GROQ_API_KEY` / `GEMINI_API_KEY` | The respective provider | The provider's console |
| `OLLAMA_BASE_URL` | Fully local LLM via [Ollama](https://ollama.com) | `ollama pull llama3.1` |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Adzuna India listings | Free at <https://developer.adzuna.com> |
| `JOOBLE_API_KEY` | Jooble listings | Free at <https://jooble.org/api/about> |
| `JOBPILOT_OFFLINE=1` | Use bundled sample data (fictional companies), no network | – |
| `EMBEDDINGS` | `auto` (default), `st` (sentence-transformers), `lite` (built-in) | – |
| `HTTP_CONTACT` | Contact string added to the User-Agent sent to job APIs (some ask for one) | – |
| `PORT` | Server port (default 8000) | – |

`.env` is in `.gitignore`. Never commit keys.

**What the LLM does and doesn't do:** it only fills fields the rule-based extractors missed, and every value it returns must
appear in your own text (resume or pasted post), or it is thrown away. The core app needs no LLM at all.

---

## Job sources and their terms

| Source | Key | Limits we respect | Attribution |
|---|---|---|---|
| Greenhouse / Lever / Ashby / SmartRecruiters | none | public job-board APIs, 6 h cache, ≥0.5 s between calls per host | "{Company} careers via {ATS}", links go to the employer |
| Adzuna | app id + key | free tier, 6 h cache | "Jobs by Adzuna" + link |
| Jooble | key | 6 h cache | "Source: Jooble" + original link |
| Remotive | none | ≤ 4 fetches/day (12 h cache), 30 s spacing | "Source: Remotive", links to Remotive |
| Jobicy | none | ≤ hourly (6 h cache) | "Source: Jobicy", links back |
| Himalayas | none | 20 jobs/request, 6 h cache | "Source: Himalayas", links to the Himalayas job page |

No LinkedIn or X scraping, ever. Those posts only come in when you paste or share them.

**companies.yaml** lists the 60 employers whose boards are queried. Each one was checked against the live API on 2026-12-16
(board exists and lists at least one India job). To re-check or after adding companies:

```bash
.venv/bin/python scripts/verify_companies.py
```

---

## How it works

```
 Browser (PWA: static/index.html, app.js, app.css, sw.js)
      │  fetch /api/...
      ▼
 FastAPI (app/main.py) ── routers/ profile · jobs · share · chat · tracker
      │
      ├── resume.py      PDF → text → profile (regex + sections, optional LLM gap-fill)
      ├── ingest.py      sources/* → filters.py → dedupe.py → skills.py + embeddings.py → SQLite
      ├── share.py       pasted post → role/company/contact/deadline
      ├── matching.py    score = skills + semantic + role + level + location + recency, with reasons
      ├── chat.py        intent + filters → ranked jobs
      ├── tracker.py     status machine, deadlines, follow-ups
      └── db.py          SQLite (data/jobpilot.db)
```

See **LEARN.md** for a module-by-module explanation, and **NOTES.md** for every design decision.

### Project layout
```
app/            backend (one module per concern, routers/ for HTTP, sources/ for job APIs)
app/sample_data offline payloads in each API's real format (fictional companies)
static/         the PWA (no build step)
tests/          pytest suite, runs offline in ~2 s
scripts/        verify_companies.py, sample-data / icon / test-resume generators
companies.yaml  verified employer boards
data/           your database and uploaded resume (gitignored)
```

### API (also browsable at <http://localhost:8000/docs>)
| Method & path | Purpose |
|---|---|
| `GET/PUT /api/profile` · `POST /api/profile/resume` | profile, resume upload |
| `POST /api/jobs/refresh` · `GET /api/jobs` · `GET /api/jobs/{id}` · `GET /api/jobs/sources` · `GET /api/jobs/skill-gaps` | jobs |
| `POST /api/share/extract` · `POST /api/share/save` | Share to JobPilot |
| `POST /api/chat` · `GET/DELETE /api/chat/history` | chat |
| `GET/POST /api/applications` · `PATCH/DELETE /api/applications/{id}` · `POST /api/applications/{id}/followed-up` · `GET /api/applications/reminders` | tracker |
| `GET/POST /api/contacts` · `PATCH/DELETE /api/contacts/{id}` | referrals |

---

## Privacy
Everything is stored locally in `data/`. Nothing about you is sent anywhere unless you set an LLM provider: then the resume
text (once, at upload) and pasted posts go to that provider. Use `ollama` to keep even that local. Job APIs only receive
search terms, never your profile.

## Troubleshooting
- **"0 jobs" after refresh**: open Profile → Job sources to see each source's status. Corporate or college Wi-Fi sometimes blocks APIs.
- **Resume fields empty**: scanned or image PDFs have no text layer. Type the profile in by hand, or export your resume as a text PDF.
- **Want semantic embeddings later?** Install them with the command below, then restart; stored jobs are re-embedded automatically on startup.

```bash
.venv/bin/pip install -r requirements-ml.txt --extra-index-url https://download.pytorch.org/whl/cpu
```

- **Reset everything**: stop the server and delete `data/`.

## Roadmap (phase 2, not built yet)
Truthful resume tailoring with a before/after diff · application and referral drafts with Gmail send-only (one click per email
after review, max 10/day) · Prep tab: interview topics, DSA log, campus drives · stats: replies by source and resume version.
