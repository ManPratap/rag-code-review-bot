# Retrieval-Augmented Code Review Bot

An AI reviewer for GitHub pull requests. It indexes a repository, retrieves the code, past review comments and style rules most relevant to each changed file, and asks an LLM for grounded, structured review comments — which it can post straight back onto the PR.

**Stack:** Python · FastAPI · ChromaDB · tree-sitter · BGE embeddings · Groq (gpt-oss-120b) · SQLite · React + Vite + Tailwind · Node/Express · Octokit · Docker

**Highlights**
- Code is split into syntax-aware chunks with tree-sitter, embedded with `bge-small-en-v1.5`, and stored in three Chroma collections per repo: code, past review history, and style guide
- The LLM must return structured JSON tied to specific lines, and is told not to invent nitpicks — a clean PR should get zero comments
- A thin Node service handles GitHub webhooks (HMAC verification, fast ack for GitHub's 10-second timeout) and posts line comments; the Python backend does all the AI work behind one REST API that the dashboard also uses
- React dashboard to index repos, analyse PRs and browse past reviews
- An evaluation on 24 real changes to Django, pytest and mypy that were merged with a bug in them ([how it works](#5-does-it-find-real-bugs); not scored yet)
- Tests run without network access or API keys

The system is split into three services:

```
code-review-pr/
├── backend/       FastAPI — RAG pipeline (chunking, embeddings, retrieval, LLM)
├── frontend/       React dashboard — Dashboard / Knowledgebase / Reviews / Settings
├── github-bot/       Node/Express — receives GitHub webhooks, posts PR comments
├── datasets/       24 real bug-introducing changes used to score the bot
├── docs/            Architecture doc
└── docker-compose.yml
```

Read `docs/architecture.md` first if you want the "why three services"
explanation — this README is just the exact commands to get it running.

---

## 0. Prerequisites

- Python 3.10+
- Node.js 18+
- A GitHub personal access token (Settings → Developer settings →
  Personal access tokens → generate one with `repo` scope)
- A Groq API key (free — console.groq.com/keys)
- [ngrok](https://ngrok.com/download) — only needed if you want live
  webhooks from real GitHub PRs; not needed to test the MVP locally

---

## 1. Backend

```bash
cd backend
python -m venv venv

source venv/bin/activate        # macOS/Linux
venv\Scripts\activate           # Windows

pip install -r requirements.txt
cp .env.example .env
```

Open `backend/.env` and fill in:
- `GITHUB_TOKEN` — your personal access token
- `GROQ_API_KEY` — free key from console.groq.com/keys

Leave `INTERNAL_API_TOKEN` as-is for local dev, or change it — just
make sure the same value ends up in `github-bot/.env` too (step 3).

Run it:

```bash
python app.py
```

(or equivalently: `uvicorn app.main:app --reload --port 8000`)

First run downloads the embedding model (~130MB) — that's normal,
it's cached after that. Confirm it's up:

```bash
curl http://localhost:8000/health
# {"status":"ok"}
```

Interactive API docs: `http://localhost:8000/docs` — useful for
testing endpoints before the frontend is wired up.

---

## 2. Frontend

Open a **second terminal**:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. You'll see four pages in the sidebar:
Dashboard, Knowledgebase, Reviews, Settings.

---

## 3. github-bot (only needed for live webhooks — skip to step 4 to test without it)

Open a **third terminal**:

```bash
cd github-bot
npm install
cp .env.example .env
```

Fill in `github-bot/.env`:
- `GITHUB_TOKEN` — same token as the backend
- `INTERNAL_API_TOKEN` — must exactly match `backend/.env`'s value

Run it:

```bash
npm start
```

```bash
curl http://localhost:3001/health
# {"status":"ok"}
```

---

## 4. Test the MVP end to end (no webhook needed yet)

1. Go to the **Knowledgebase** page. Enter a small public `owner/repo`
   (10-50 files — don't start with something huge) and click **Index
   repository**. Watch the backend terminal — it clones the repo,
   chunks every file with tree-sitter, embeds the chunks into Chroma.
2. Find a real PR number on that repo (or open a test PR on your own
   fork with an obvious issue in it).
3. Go to the **Dashboard** page, enter the same `owner/repo` and the
   PR number, click **Analyze PR**. The backend fetches the diff,
   retrieves context, calls the LLM, and returns structured issues —
   which render as cards.
4. Check the **Reviews** page — the PR you just analyzed should be
   listed; click it to re-expand its comments (this is reading back
   from the database, confirming persistence works).

Zero issues on a clean PR is correct behavior — the prompt is
instructed not to invent nitpicks.

---

## 5. Does it find real bugs?

**Scores: not run yet.** The dataset and the scoring are ready, and the
numbers will go here once the bot has been run on all 24 changes.

### The dataset

`datasets/regressions.json` holds 24 real changes (20 from Django, 2 from
pytest, 2 from mypy). Each one was reviewed by people, merged, and later named
by a maintainer as the cause of a bug, for example "Regression in 9a444d1136".
The later fix tells us which lines were wrong, so nobody on this project
decides what counts as a bug.

`scripts/build_regression_set.py` finds these in git history. It keeps changes
from July 2024 onwards that touch at most 2 source files and 150 lines, and
takes the newest 20 per repository. No case was added or removed by hand.

### The scoring

The bot reviews each change with the repository indexed as it was just before
that change, so it can't see the fix. There are three runs per change:

| Run | Question it answers |
|---|---|
| `buggy` | Does the bot find the bug? |
| `buggy-no-context` | Does it do as well without retrieval? If so, the RAG part isn't helping. |
| `fixed` | How much does it comment on the later fix? |

A comment within 3 lines of the bug is counted as *near* it. On a short diff
that can happen by luck, so the report prints how often random comments would
manage it. A bug counts as *found* only after a person reads the comment and
confirms that it describes the same problem.

### Limits

- 24 cases is a small set, so the report prints a 95% range with every rate.
- 20 of the 24 come from Django, so this says little about other codebases, and
  nothing about JavaScript (every case is Python).
- These bugs got past human reviewers, so they are harder than average.
- A comment away from the known bug may still be right. The report gives the
  number of comments per change but doesn't call the rest wrong.
- Past review comments are left out of the index here, because they could
  include discussion written after the change.

### Run it

```bash
mkdir -p ~/src && cd ~/src
git clone https://github.com/django/django
git clone https://github.com/pytest-dev/pytest
git clone https://github.com/python/mypy

cd path/to/this/repo/backend
python scripts/eval_harness.py run --clones ~/src --results ../datasets/results.json
```

This makes 83 LLM calls. It saves after each change and picks up where it left
off, so if Groq's daily limit stops it, run the same command again later. Then
open `results.json`, add `"same_bug": true` or `false` to each comment near a
bug, and print the scores:

```bash
python scripts/eval_harness.py report --results ../datasets/results.json
```

### Tests

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest
```

---

## 6. (Optional) Live webhook on real PRs

1. `ngrok http 3001` (or `8000` if using Path B — see
   `docs/architecture.md`) → copy the `https://...ngrok...` URL.
2. GitHub → Settings → Developer settings → GitHub Apps → New GitHub App:
   - Webhook URL: `https://<ngrok-url>/webhook`
   - Webhook secret: generate a random string, put it in **both**
     `backend/.env` and `github-bot/.env` as `GITHUB_WEBHOOK_SECRET`
   - Permissions: **Pull requests: Read & write**, **Contents: Read**
   - Subscribe to: **Pull request**
3. Install the app on a test repo you own (don't test against a repo
   you don't control).
4. Open a PR. Watch the `github-bot` terminal — the webhook fires,
   calls the backend, and posts comments onto the real PR.

---

## 7. Running with Docker instead

```bash
cp backend/.env.example backend/.env      # fill in tokens/keys as above
cp github-bot/.env.example github-bot/.env
docker compose up --build
```

This starts `backend` (port 8000) and `github-bot` (port 3001). The
frontend is intentionally **not** in `docker-compose.yml` — run it
locally with `npm run dev` during development (see
`docker-compose.yml`'s bottom comment for how to containerize it for
a real deployment).

---

## Troubleshooting

- **`GITHUB_TOKEN not set`** — you skipped the `.env` setup in step 1.
- **Every review fails with a 404 from Groq** — the model was retired. Set
  `LLM_MODEL` in `backend/.env` to a current one from
  [Groq's list](https://console.groq.com/docs/deprecations).
- **Chroma errors on first run** — delete `backend/vectorstore/` and
  re-index; it's a safe-to-wipe cache.
- **CORS errors in the browser console** — confirm the backend is on
  port 8000 and frontend on 5173; `app/main.py`'s CORS config only
  allows that exact origin.
- **`uvicorn app:app` fails with an AttributeError** — use
  `python app.py` or `uvicorn app.main:app` instead. See the comment
  at the top of `backend/app.py` — it and the `backend/app/` package
  can't both be named `app` without this caveat, that's a real Python
  quirk, not a typo.
- **github-bot says "isn't indexed yet"** — index the repo from the
  Knowledgebase page before triggering a PR review.
