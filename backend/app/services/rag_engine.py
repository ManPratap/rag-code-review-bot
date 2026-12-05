"""
The actual RAG pipeline: given a changed file's diff, retrieve grounding
context from vector_store.py, then call the LLM to produce structured,
grounded review comments.

The prompt forces every issue to cite either a diff line or a retrieved
reference chunk — no reference, no comment. This is what the eval
harness (scripts/eval_harness.py) checks against real historical PRs.
"""

import json
from dataclasses import dataclass

from openai import OpenAI

from app.core.config import settings
from app.services.vector_store import get_collections

# Groq exposes an OpenAI-compatible API, so the official openai SDK
# works unchanged — we just point base_url at Groq and use a Groq key.
client = OpenAI(api_key=settings.groq_api_key, base_url=settings.groq_base_url)

SYSTEM_PROMPT = """You are a senior software engineer performing a pull request review.

Rules:
- Only flag real issues: memory leaks, security vulnerabilities, race conditions,
  performance problems, duplicated logic, naming/style violations that break the
  team's stated conventions, and obvious bugs.
- Do NOT invent stylistic nitpicks with no real justification. If the diff is clean,
  return an empty issues list — do not manufacture a comment to seem useful.
- Every issue must cite either a specific line in the diff, or a "reference" from
  the provided context (similar code elsewhere, a past comment, or a style rule).
  If you cannot point to a concrete reason, do not include the issue.
- Respond with ONLY valid JSON, no prose, no markdown fences, matching this schema:

{
  "issues": [
    {
      "file": "string",
      "line": number,
      "severity": "HIGH" | "MEDIUM" | "LOW",
      "issue": "string - what's wrong",
      "suggestion": "string - concrete fix",
      "reference": "string or null - which retrieved chunk grounded this, if any"
    }
  ]
}"""


@dataclass
class RetrievedContext:
    similar_code: list[dict]
    past_comments: list[dict]
    style_rules: list[dict]


def retrieve_context(repo_full_name: str, changed_code: str, top_k: int = 5) -> RetrievedContext:
    collections = get_collections(repo_full_name)

    code_results = collections["code_chunks"].query(query_texts=[changed_code], n_results=top_k)
    comment_results = collections["review_history"].query(query_texts=[changed_code], n_results=top_k)
    style_results = collections["style_guide"].query(query_texts=[changed_code], n_results=3)

    def _unpack(results):
        if not results["documents"] or not results["documents"][0]:
            return []
        return [
            {"text": doc, "metadata": meta, "distance": dist}
            for doc, meta, dist in zip(results["documents"][0], results["metadatas"][0], results["distances"][0])
        ]

    return RetrievedContext(
        similar_code=_unpack(code_results),
        past_comments=_unpack(comment_results),
        style_rules=_unpack(style_results),
    )


def _format_context(retrieved: RetrievedContext) -> str:
    parts = []

    if retrieved.similar_code:
        parts.append("SIMILAR CODE ELSEWHERE IN THE REPO:")
        for c in retrieved.similar_code[:3]:
            meta = c["metadata"]
            parts.append(f"--- {meta['file_path']}:{meta['start_line']} ({meta.get('symbol_name') or 'unnamed'}) ---")
            parts.append(c["text"][:500])

    if retrieved.past_comments:
        parts.append("\nPAST REVIEW COMMENTS ON SIMILAR CODE:")
        for c in retrieved.past_comments[:3]:
            parts.append(f"- ({c['metadata'].get('file_path')}) {c['text'][:300]}")

    if retrieved.style_rules:
        parts.append("\nRELEVANT STYLE GUIDE RULES:")
        for c in retrieved.style_rules[:2]:
            parts.append(f"- {c['text'][:300]}")

    return "\n".join(parts) if parts else "(no relevant historical context found)"


def generate_review(file_path: str, diff_text: str, retrieved: RetrievedContext) -> list[dict]:
    context_block = _format_context(retrieved)

    user_prompt = f"""FILE: {file_path}

CHANGED CODE (diff):
{diff_text}

REPOSITORY CONTEXT:
{context_block}

Review the changed code above using the repository context. Respond with JSON only."""

    response = client.chat.completions.create(
        model=settings.llm_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
    )

    try:
        parsed = json.loads(response.choices[0].message.content)
        return parsed.get("issues", [])
    except (json.JSONDecodeError, KeyError):
        return []


def review_pull_request(repo_full_name: str, changed_files: list) -> list[dict]:
    """Orchestrates retrieve + generate across every changed file in a PR.
    changed_files: list of objects with .filename and .patch (see github_service.ChangedFile)."""
    all_issues = []
    for f in changed_files:
        if not f.patch:
            continue
        retrieved = retrieve_context(repo_full_name, f.patch)
        issues = generate_review(f.filename, f.patch, retrieved)
        all_issues.extend(issues)
    return all_issues
