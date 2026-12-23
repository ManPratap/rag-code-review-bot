"""
Builds the evaluation dataset from git history. No API key or labelling by
hand is needed, and the same clones always give the same candidates.

The idea: when a maintainer fixes a bug they often name the change that
caused it ("Regression in <sha>", "introduced in #12716"). That gives us

    culprit  a real change that was reviewed, merged, and had a bug in it
    fix      the later change that proves the bug was real
    bug_lines  the lines the fix had to touch that the culprit had written

So "did the bot find it?" has an answer that a maintainer wrote, not us.

Usage (run from backend/):
    python scripts/build_regression_set.py --clones ~/src \
        --repos pytest-dev/pytest pallets/click --out ../datasets/regressions.json

Each clone must be a full clone at <clones>/<repo name>.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

SOURCE_EXTENSIONS = (".py", ".js", ".jsx")
CULPRIT_RE = re.compile(
    r"(?:regress\w*|introduced|broke\w*|caused|bug)\b[^.\n]{0,60}?"
    r"\b(?:in|by|from|since|after|with)\b[^.\n]{0,40}?"
    r"(?:#(?P<pr>\d{3,})|/pull/(?P<url>\d+)|\b(?P<sha>[0-9a-f]{7,40})\b)",
    re.I,
)
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def git(clone: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(clone), *args], capture_output=True, text=True, errors="replace")
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return result.stdout


def is_reviewable(path: str) -> bool:
    """Source files only. Bugs in tests and docs are a different question."""
    parts = path.lower().split("/")
    is_test = any(p in ("test", "tests", "js_tests", "testing", "docs", "doc", "test-data") for p in parts[:-1])
    name = parts[-1]
    return path.endswith(SOURCE_EXTENSIONS) and not is_test and not name.startswith("test_") and "conftest" not in name


def find_culprit_reference(message: str):
    """Returns ("pr", number), ("sha", prefix) or None."""
    match = CULPRIT_RE.search(message.replace("\n", " "))
    if not match:
        return None
    number = match["pr"] or match["url"]
    return ("pr", number) if number else ("sha", match["sha"])


def touched_old_lines(diff_u0: str) -> list[int]:
    """Old-side lines a zero-context diff touches. A hunk that only adds
    lines has none, so the lines on either side of the insertion stand in."""
    lines = []
    for row in diff_u0.splitlines():
        match = HUNK_RE.match(row)
        if not match:
            continue
        start, count = int(match[1]), int(match[2] or 1)
        lines.extend(range(start, start + count) if count else [n for n in (start, start + 1) if n > 0])
    return lines


def lines_written_by(clone: Path, culprit: str, rev: str, path: str, lines: list[int]) -> list[int]:
    """Of `lines` in path@rev, the ones git blame assigns to the culprit,
    numbered as they were in the culprit's own version of the file."""
    total = git(clone, "show", f"{rev}:{path}").count("\n") + 1
    found = []
    for line in lines:
        if line > total:
            continue
        try:
            header = git(clone, "blame", "--porcelain", "-L", f"{line},{line}", rev, "--", path).split("\n", 1)[0].split()
        except RuntimeError:  # insertion point past the last line
            continue
        if header[0] == culprit:
            found.append(int(header[1]))
    return found


def build_case(clone: Path, repo: str, fix: str, culprit: str, pr_number, max_changed: int, max_files: int):
    if len(git(clone, "log", "-1", "--format=%P", culprit).split()) != 1:
        return None  # merge commits have no single diff
    numstat = [row.split("\t") for row in git(clone, "diff", "--no-renames", "--numstat", f"{culprit}^", culprit).splitlines()]
    files = {path: int(added) + int(deleted) for added, deleted, path in numstat if is_reviewable(path) and added != "-"}
    if not files or len(files) > max_files or sum(files.values()) > max_changed:
        return None

    bug_lines = []
    for path in files:
        diff = git(clone, "diff", "--no-renames", "-U0", f"{fix}^", fix, "--", path)
        if not diff or "deleted file mode" in diff or "new file mode" in diff:
            continue
        for line in lines_written_by(clone, culprit, f"{fix}^", path, touched_old_lines(diff)):
            bug_lines.append({"file": path, "line": line})
    if not bug_lines:
        return None

    def meta(sha):
        subject, date = git(clone, "log", "-1", "--format=%s%x1f%cs", sha).strip().split("\x1f")
        return {"sha": sha, "subject": subject, "date": date}

    return {
        "id": f"{repo.split('/')[1]}-{culprit[:10]}",
        "repo": repo,
        "pr_number": pr_number,
        "culprit": meta(culprit),
        "fix": meta(fix),
        "files": sorted(files),
        "bug_lines": sorted({(b["file"], b["line"]) for b in bug_lines}),
    }


def find_cases(clone: Path, repo: str, since: str, max_changed: int, max_files: int) -> list[dict]:
    pr_to_sha = {}
    for row in git(clone, "log", "--format=%H%x1f%s").splitlines():
        sha, subject = row.split("\x1f", 1)
        if match := re.search(r"\(#(\d+)\)\s*$", subject):
            pr_to_sha.setdefault(match[1], sha)
    sha_to_pr = {sha: int(pr) for pr, sha in pr_to_sha.items()}

    cases, seen = [], set()
    for record in git(clone, "log", "--no-merges", f"--since={since}", "--format=%x1e%H%x1f%B").split("\x1e")[1:]:
        fix, message = record.split("\x1f", 1)
        reference = find_culprit_reference(message)
        if not reference:
            continue
        kind, value = reference
        try:
            culprit = pr_to_sha.get(value) if kind == "pr" else git(clone, "rev-parse", "--verify", "-q", f"{value}^{{commit}}").strip()
            if not culprit or culprit == fix or culprit in seen:
                continue
            if git(clone, "log", "-1", "--format=%cs", culprit).strip() < since:
                continue
            case = build_case(clone, repo, fix, culprit, sha_to_pr.get(culprit), max_changed, max_files)
        except RuntimeError:
            continue
        if case:
            seen.add(culprit)
            cases.append(case)
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--clones", required=True, type=Path)
    parser.add_argument("--repos", required=True, nargs="+", help="owner/name")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--since", default="2024-07-01", help="culprit and fix must both be newer than this")
    parser.add_argument("--max-changed", type=int, default=150, help="changed source lines")
    parser.add_argument("--max-files", type=int, default=2)
    parser.add_argument("--newest", type=int, default=20, help="keep at most this many per repo, newest first")
    args = parser.parse_args()

    found = []
    for name in args.repos:
        cases = find_cases(args.clones / name.split("/")[1], name, args.since, args.max_changed, args.max_files)
        kept = sorted(cases, key=lambda case: case["culprit"]["date"], reverse=True)[:args.newest]
        print(f"{name}: {len(cases)} candidates, kept {len(kept)}")
        found.extend(kept)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(found, indent=2) + "\n")
