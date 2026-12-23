"""
The actual RAG pipeline: given a changed file's diff, retrieve grounding
context from vector_store.py, then call the LLM to produce structured,
grounded review comments.

The prompt forces every issue to cite either a diff line or a retrieved
reference chunk — no reference, no comment. scripts/eval_harness.py
measures how well this works on real changes that shipped a bug.
"""

import json
import re
from dataclasses import dataclass

from openai import OpenAI

from app.core.config import settings
from app.services.vector_store import get_collections

# Groq exposes an OpenAI-compatible API, so the official openai SDK
# works unchanged — we just point base_url at Groq and use a Groq key.
client = OpenAI(api_key=settings.groq_api_key or "not-set", base_url=settings.groq_base_url)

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
- Each diff line starts with its line number in the new version of the file. Use
  that number for "line". Removed lines have no number: cite the nearest numbered one.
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


class ReviewError(Exception):
    """The model's reply could not be read. Kept apart from "no issues", so a
    failed review never looks like a clean PR."""


_HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_SEVERITIES = {"HIGH", "MEDIUM", "LOW"}


def number_diff_lines(patch: str) -> tuple[str, set[int]]:
    """Puts the new-file line number in front of each diff line.

    A raw patch only says where each hunk starts, which left the model
    counting lines in its head to fill in "line". Also returns the numbers
    that appear, because GitHub rejects comments on any other line."""
    numbered, commentable, line = [], set(), None
    for row in patch.splitlines():
        header = _HUNK_HEADER.match(row)
        if header:
            line = int(header[1])
            numbered.append(row)
        elif line is None or row.startswith(("-", "\\")):
            numbered.append(f"{'':>6} {row}")
        else:
            numbered.append(f"{line:>6} {row}")
            commentable.add(line)
            line += 1
    return "\n".join(numbered), commentable


def clean_issues(raw_issues, file_path: str, commentable: set[int]) -> list[dict]:
    """Model output is untrusted input: keep only what the API schema and
    GitHub will accept. A line outside the diff becomes None, so the issue is
    still shown on the dashboard but not posted to the wrong place."""
    if not isinstance(raw_issues, list):
        raise ReviewError(f"expected a list of issues, got {type(raw_issues).__name__}")
    cleaned = []
    for raw in raw_issues:
        if not isinstance(raw, dict) or not raw.get("issue"):
            continue
        try:
            line = int(raw.get("line"))
        except (TypeError, ValueError):
            line = None
        severity = str(raw.get("severity", "")).upper()
        cleaned.append({
            "file": file_path,  # each call reviews one file, so don't let the model rename it
            "line": line if line in commentable else None,
            "severity": severity if severity in _SEVERITIES else "LOW",
            "issue": str(raw["issue"]),
            "suggestion": str(raw.get("suggestion") or ""),
            "reference": str(raw["reference"]) if raw.get("reference") else None,
        })
    return cleaned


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
    numbered_diff, commentable = number_diff_lines(diff_text)

    user_prompt = f"""FILE: {file_path}

CHANGED CODE (diff):
{numbered_diff}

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
        raw_issues = parsed["issues"]
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        raise ReviewError(f"unreadable model reply for {file_path}: {e!r}") from e
    return clean_issues(raw_issues, file_path, commentable)
