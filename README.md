# Retrieval-Augmented Code Review Bot

An AI reviewer for GitHub pull requests. It indexes a repository, retrieves the code, past review comments and style rules most relevant to each changed file, and asks an LLM for grounded, structured review comments — which it can post straight back onto the PR.

**Stack:** Python · FastAPI · ChromaDB · tree-sitter · BGE embeddings · Groq (Llama 3.3) · SQLite · React + Vite + Tailwind · Node/Express · Octokit · Docker

**Highlights**
- Code is split into syntax-aware chunks with tree-sitter, embedded with `bge-small-en-v1.5`, and stored in three Chroma collections per repo: code, past review history, and style guide
- The LLM must return structured JSON tied to specific lines, and is told not to invent nitpicks — a clean PR should get zero comments
- A thin Node service handles GitHub webhooks (HMAC verification, fast ack for GitHub's 10-second timeout) and posts line comments; the Python backend does all the AI work behind one REST API that the dashboard also uses
- React dashboard to index repos, analyse PRs and browse past reviews
- An evaluation harness scores the bot against human review comments (precision, recall, noise rate)

The system is split into three services:

```
code-review-pr/
├── backend/       FastAPI — RAG pipeline (chunking, embeddings, retrieval, LLM)
├── frontend/       React dashboard — Dashboard / Knowledgebase / Reviews / Settings
├── github-bot/       Node/Express — receives GitHub webhooks, posts PR comments
├── datasets/       Example eval dataset for scoring the bot's accuracy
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

## 5. Measure accuracy with the eval harness

1. Pick an indexed repo. Find **20-30 real merged PRs** that had
   substantive review comments.
2. For each, note what a human reviewer flagged: file, line, one-line
   description. Save in the format shown in
   `datasets/eval_set.example.json`, as `datasets/eval_set.json`.
3. Run:

```bash
cd backend
python scripts/eval_harness.py --dataset ../datasets/eval_set.json
```

Prints precision, recall, noise rate. This step takes longer than the
coding did — budget a real day for labeling.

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
