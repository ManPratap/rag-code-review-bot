"""
Scores the review bot on real changes that were merged with a bug in them.

datasets/regressions.json (built by build_regression_set.py) lists changes
that maintainers later named as the cause of a bug. For each one the bot sees
what a reviewer would have seen that day: the change's own diff, with the repo
indexed as it was just BEFORE the change, so the later fix can't leak in.

Three variants per case:
    buggy             the change that introduced the bug
    buggy-no-context  same diff, no retrieval: does the RAG part help?
    fixed             the later fix: does the bot still complain there?

Usage (run from backend/, needs GROQ_API_KEY):
    python scripts/eval_harness.py run --clones ~/src --results ../datasets/results.json
    python scripts/eval_harness.py report --results ../datasets/results.json

`run` saves after every call and skips what is already done, so it can stop at
a rate limit and be started again later.

A comment near the bug may still be about something else. `report` therefore
counts a bug as caught only after a person has read the comment and set
"same_bug" to true or false on it in the results file.
"""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

LINE_TOLERANCE = 3
VARIANTS = ("buggy", "buggy-no-context", "fixed")
DEFAULT_CASES = Path(__file__).resolve().parents[2] / "datasets" / "regressions.json"


# ---------- scoring: plain functions, covered by tests/test_eval_harness.py ----------

def near_bug(file: str, line, bug_lines) -> bool:
    return line is not None and any(file == f and abs(line - n) <= LINE_TOLERANCE for f, n in bug_lines)


def chance_of_hit(commentable: dict[str, list[int]], bug_lines, comments: int) -> float:
    """How often `comments` comments dropped on random diff lines would land
    near the bug. On a tiny diff nearly every line is near it, so a location
    match means little unless it beats this number."""
    spots = [(f, n) for f, numbers in commentable.items() for n in numbers]
    if not spots or not comments:
        return 0.0
    share = sum(near_bug(f, n, bug_lines) for f, n in spots) / len(spots)
    return 1 - (1 - share) ** comments


def wilson_interval(hits: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% range for a rate. With this few cases it is wide, so we print it."""
    if not total:
        return 0.0, 0.0
    rate = hits / total
    centre = rate + z * z / (2 * total)
    spread = z * math.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return max(0.0, (centre - spread) / scale), min(1.0, (centre + spread) / scale)


def summarise(records: list[dict]) -> dict:
    """Scores one variant. Failed calls are counted, never treated as clean."""
    done = [r for r in records if not r.get("error")]
    located, caught, unjudged, chance, comments = 0, 0, 0, 0.0, 0
    for r in done:
        comments += len(r["issues"])
        near = [i for i in r["issues"] if near_bug(i["file"], i["line"], r["bug_lines"])]
        located += bool(near)
        caught += any(i.get("same_bug") for i in near)
        unjudged += sum(i.get("same_bug") is None for i in near)
        placed = sum(i["line"] is not None for i in r["issues"])
        chance += chance_of_hit(r["commentable"], r["bug_lines"], placed)
    return {
        "cases": len(done), "failed": len(records) - len(done), "comments": comments,
        "silent": sum(not r["issues"] for r in done),
        "located": located, "chance": chance, "caught": caught, "unjudged": unjudged,
    }


def report(results: dict) -> str:
    out = [f"Model: {results['model']}   Embeddings: {results['embedding_model']}", ""]
    for variant in VARIANTS:
        records = [r for r in results["records"].values() if r["variant"] == variant]
        if not records:
            continue
        s = summarise(records)
        n = s["cases"]
        out.append(f"[{variant}]  {n} changes reviewed, {s['failed']} failed")
        if n:
            out.append(f"  comments per change:   {s['comments'] / n:.1f}  ({s['silent']} changes got none)")
        if n and variant != "fixed":
            low, high = wilson_interval(s["located"], n)
            out.append(f"  commented near bug:    {s['located']}/{n} ({s['located'] / n:.0%}, 95% range {low:.0%}-{high:.0%})")
            out.append(f"  same by luck:          {s['chance']:.1f}/{n}")
            if s["unjudged"]:
                out.append(f"  described the bug:     not known yet, {s['unjudged']} comments need same_bug set")
            else:
                low, high = wilson_interval(s["caught"], n)
                out.append(f"  described the bug:     {s['caught']}/{n} ({s['caught'] / n:.0%}, 95% range {low:.0%}-{high:.0%})")
        out.append("")
    return "\n".join(out)


# ---------- running the bot ----------

def git(clone: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(clone), *args], check=True, capture_output=True, text=True, errors="replace").stdout


def patch_for(clone: Path, sha: str, path: str) -> str:
    """One file's diff in the form GitHub's API returns it (hunks only)."""
    diff = git(clone, "diff", "--no-renames", f"{sha}^", sha, "--", path)
    start = diff.find("\n@@ ")
    return diff[start + 1:] if start >= 0 else ""


def index_before(clone: Path, repo: str, sha: str, worktree: Path):
    from app.services.vector_store import index_repository, index_style_guide_files

    if worktree.exists():
        git(worktree, "checkout", "-q", "--detach", "-f", f"{sha}^")
    else:
        git(clone, "worktree", "add", "-q", "--detach", str(worktree), f"{sha}^")
    index_repository(repo, str(worktree))
    index_style_guide_files(repo, str(worktree))


def review_change(clone: Path, case: dict, variant: str) -> dict:
    """Runs the same retrieve + generate steps as POST /api/pr/analyze."""
    from app.services.rag_engine import (
        RetrievedContext, ReviewError, generate_review, number_diff_lines, retrieve_context,
    )

    sha = case["fix" if variant == "fixed" else "culprit"]["sha"]
    issues, commentable, error = [], {}, None
    for path in case["files"]:
        patch = patch_for(clone, sha, path)
        if not patch:
            continue
        commentable[path] = sorted(number_diff_lines(patch)[1])
        no_context = variant == "buggy-no-context"
        context = RetrievedContext([], [], []) if no_context else retrieve_context(case["repo"], patch)
        try:
            issues.extend(generate_review(path, patch, context))
        except ReviewError as e:
            error = str(e)
    return {
        "case": case["id"], "variant": variant, "error": error, "issues": issues,
        "commentable": commentable, "bug_lines": [] if variant == "fixed" else case["bug_lines"],
    }


def run(args):
    from openai import APIStatusError, RateLimitError
    from app.core.config import settings

    cases = json.loads(args.cases.read_text())[:args.limit]
    results = json.loads(args.results.read_text()) if args.results.exists() else {
        "model": settings.llm_model, "embedding_model": settings.embedding_model, "records": {},
    }
    if results["model"] != settings.llm_model:
        sys.exit(f"{args.results} holds results for {results['model']}; use another file for {settings.llm_model}")

    with tempfile.TemporaryDirectory() as tmp:
        clones = {}
        try:
            for case in cases:
                for variant in args.variants:
                    key = f"{case['id']}/{variant}"
                    if key in results["records"] and not results["records"][key]["error"]:
                        continue
                    clone = args.clones / case["repo"].split("/")[1]
                    if variant != "buggy-no-context":
                        clones[clone] = Path(tmp) / clone.name
                        target = case["fix" if variant == "fixed" else "culprit"]["sha"]
                        index_before(clone, case["repo"], target, clones[clone])
                    while True:
                        try:
                            record = review_change(clone, case, variant)
                            break
                        except RateLimitError as e:
                            wait = float(e.response.headers.get("retry-after") or 60)
                            if wait > args.max_wait:
                                sys.exit(f"Rate limit: try again in {wait / 60:.0f} minutes. Finished work is saved.")
                            time.sleep(wait + 1)
                        except APIStatusError as e:
                            sys.exit(f"The LLM API refused the request ({e.status_code}): {e.message}")
                    results["records"][key] = record
                    args.results.write_text(json.dumps(results, indent=1) + "\n")
                    print(f"{key}: {record['error'] or str(len(record['issues'])) + ' comments'}", flush=True)
        finally:
            for clone, worktree in clones.items():
                subprocess.run(["git", "-C", str(clone), "worktree", "remove", "--force", str(worktree)], capture_output=True)
    print("\n" + report(results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run")
    run_parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    run_parser.add_argument("--clones", type=Path, required=True, help="folder holding full clones, one per repo name")
    run_parser.add_argument("--results", type=Path, required=True)
    run_parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=list(VARIANTS))
    run_parser.add_argument("--limit", type=int, default=None, help="only the first N cases")
    run_parser.add_argument("--max-wait", type=float, default=120, help="longest rate-limit pause to sit through, in seconds")
    report_parser = commands.add_parser("report")
    report_parser.add_argument("--results", type=Path, required=True)
    parsed = parser.parse_args()
    if parsed.command == "run":
        run(parsed)
    else:
        print(report(json.loads(parsed.results.read_text())))
