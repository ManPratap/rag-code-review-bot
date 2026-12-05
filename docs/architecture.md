# Architecture

```
                    ┌─────────────┐
                    │   React     │   Dashboard / Knowledgebase / Reviews / Settings
                    │  (frontend) │
                    └──────┬──────┘
                           │ REST (axios)
                           ▼
                    ┌─────────────┐
   GitHub  ───────► │ github-bot  │   Node/Express — receives webhooks,
  (webhook)         │  (Node)     │   verifies signature, posts comments
                    └──────┬──────┘   back to GitHub via Octokit
                           │ REST (internal token)
                           ▼
                    ┌─────────────┐
                    │   backend   │   FastAPI — the actual RAG pipeline
                    │  (Python)   │
                    └──────┬──────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼             ▼
        code_chunks   review_history  style_guide      (Chroma collections,
                                                          one set per repo)
```

## Why two backend services instead of one

The Python backend does the actual intelligence — chunking with
tree-sitter, embeddings, retrieval, the LLM call. That's Python's
strength (the ML ecosystem).

`github-bot` is deliberately "dumb": it only knows how to receive a
GitHub webhook, ask the backend for a review, and use Octokit to post
the result back as PR comments. Keeping it separate means:

- GitHub's 10-second webhook timeout is handled by a service that can
  ack immediately and do the slow work (which can take 30s+ for a
  multi-file PR) without GitHub retrying the delivery.
- The backend's REST API is reusable — the React frontend and
  github-bot both call the same `/api/pr/analyze` endpoint.
- The GitHub integration layer stays thin and swappable: the RAG engine
  doesn't know or care whether a request came from a webhook, a cron
  job, or the dashboard.

## Two ways to receive webhooks

`backend/app/github_webhook.py` also implements a direct FastAPI
webhook receiver, so you can skip `github-bot` entirely and run just
the backend if you don't want to stand up a second service. See that
file's docstring — only point your GitHub App's webhook URL at ONE of
the two receivers, never both, or you'll get duplicate comments.

## Data flow for a single PR review

1. Developer opens/updates a PR.
2. GitHub fires a `pull_request` webhook → `github-bot` (or, if using
   Path B, straight to the backend).
3. `github-bot` verifies the HMAC signature, acks GitHub, then calls
   `POST /api/pr/analyze` on the backend with `{full_name, pr_number}`.
4. Backend fetches the diff via PyGithub, and for each changed file:
   - retrieves similar code, past review comments, and style rules
     from the three Chroma collections for that repo
   - sends the diff + retrieved context to the LLM with a prompt that
     forces grounded, structured JSON output
5. Backend persists the issues to SQLite and returns them.
6. `github-bot` posts each issue as a real line comment on the PR via
   Octokit.
7. The React dashboard reads the same data back out through
   `GET /api/prs` and `GET /api/pr/{id}/comments`.
