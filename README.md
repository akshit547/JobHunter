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
- **Auto-apply on command**: say *"apply to my top 5 matches"* (or *"auto apply above 60"*). JobPilot tailors a resume
  for each job. Email jobs get a ready draft, or are sent automatically if you turn on Auto-send. Portal jobs get a
  copy-paste kit, and you press Submit.
- **Truthful resume tailoring** with a before/after diff and PDF. A guard rejects any invented number, skill or name.
- **Application and referral emails** with Gmail send-only, max 10 a day. Without Gmail, emails go to a local outbox.
- **Prep tab**: interview topics by track, DSA log with streak, campus drives with eligibility and reminders.
- **Stats**: reply rate by source and by resume version.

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

### Auto-apply
1. Save the jobs you like to the tracker, or paste hiring posts. Posts with a recruiter email become email applications.
2. In chat: **"apply to my top 5 matches"**, "apply to top 3 above 70", or tap **🚀 Apply to top 5**.
3. **Applications → 🚀 Ready**:
   - Portal jobs: open the **Application kit**, copy the answers, download the tailored PDF, submit on the
     company site, then tap **Mark applied**.
   - Email jobs: open the **Email draft**, review it, then tap **Send**.
4. Optional: **Profile → Auto-apply → Auto-send emails** sends email applications without the review step (max 10/day,
   only to addresses from your shared posts or contacts). Portal forms are never auto-submitted, because that would break the
   sites' terms and they are protected by CAPTCHAs. See NOTES.md.

### Connect Gmail (optional, send-only)
1. In [Google Cloud Console](https://console.cloud.google.com/), create a project and enable the **Gmail API**.
2. Set up the OAuth consent screen (External, Testing) and add your own Gmail as a test user.
3. Credentials → **Create OAuth client ID → Web application**. Add the redirect URI `http://localhost:8000/api/gmail/callback`.
4. Put `GOOGLE_CLIENT_ID=...` and `GOOGLE_CLIENT_SECRET=...` in `.env`, then restart.
5. Go to **Profile → Connect Gmail**. JobPilot asks only for `gmail.send` and can't read your mail.
   Mark replies yourself with **Got a reply**.

Until you connect Gmail, "sent" emails are saved as `.eml` files in `data/outbox/` and marked *simulated*.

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
| `POST /api/resume/tailor` · `GET /api/resume/versions[/{id}[/pdf]]` · `GET /api/resume/base/pdf` | tailoring |
| `GET/POST /api/drafts` · `PATCH/DELETE /api/drafts/{id}` · `POST /api/drafts/{id}/send` | email drafts |
| `GET /api/gmail/status` · `GET /api/gmail/connect` · `GET /api/gmail/callback` · `POST /api/gmail/disconnect` | Gmail |
| `GET/PUT /api/settings` · `POST /api/autoapply` · `POST /api/applications/{id}/replied` | auto-apply |
| `GET /api/prep` · `GET /api/prep/topics` · `GET/POST /api/prep/dsa` · `DELETE /api/prep/dsa/{id}` · `POST /api/prep/drives` · `PATCH/DELETE /api/prep/drives/{id}` | prep |
| `GET /api/stats` | stats |

---

## Privacy
Everything is stored locally in `data/`. Nothing about you is sent anywhere unless you set an LLM provider: then the resume
text (once, at upload) and pasted posts go to that provider. Use `ollama` to keep even that local. Job APIs only receive
search terms, never your profile. Emails go out only through your own Gmail (send-only) once you connect it.

## Troubleshooting
- **"0 jobs" after refresh**: open Profile → Job sources to see each source's status. Corporate or college Wi-Fi sometimes blocks APIs.
- **Resume fields empty**: scanned or image PDFs have no text layer. Type the profile in by hand, or export your resume as a text PDF.
- **Want semantic embeddings later?** Install them with the command below, then restart; stored jobs are re-embedded automatically on startup.

```bash
.venv/bin/pip install -r requirements-ml.txt --extra-index-url https://download.pytorch.org/whl/cpu
```

- **Reset everything**: stop the server and delete `data/`.

## Limits (honest)
- Portal applications need your click on Submit. JobPilot prepares everything up to that point.
- Reply tracking is manual, because Gmail access is send-only by design.
- Real Gmail sending needs your own Google OAuth client (free, about 10 minutes, steps above).
