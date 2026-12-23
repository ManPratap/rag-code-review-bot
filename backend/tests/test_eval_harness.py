import subprocess
from types import SimpleNamespace

import pytest

import build_regression_set as builder
import eval_harness as harness

BUG = [["a.py", 10]]


def record(issues, error=None, variant="buggy"):
    return {"variant": variant, "error": error, "issues": issues, "bug_lines": BUG,
            "commentable": {"a.py": list(range(1, 101))}}


def issue(line, same_bug=None, file="a.py"):
    return {"file": file, "line": line, "same_bug": same_bug}


@pytest.mark.parametrize("file,line,expected", [
    ("a.py", 13, True), ("a.py", 7, True), ("a.py", 14, False), ("b.py", 10, False), ("", 10, False), ("a.py", None, False)])
def test_near_bug(file, line, expected):
    assert harness.near_bug(file, line, BUG) is expected


def test_chance_level():
    lines = {"a.py": list(range(1, 101))}  # 7 of 100 lines are within 3 of line 10
    assert harness.chance_of_hit(lines, BUG, 1) == pytest.approx(0.07)
    assert harness.chance_of_hit(lines, BUG, 2) == pytest.approx(1 - 0.93 ** 2)
    assert harness.chance_of_hit({"a.py": [10]}, BUG, 1) == 1.0
    assert harness.chance_of_hit(lines, BUG, 0) == 0.0


def test_summary_separates_near_from_caught_and_counts_failures():
    s = harness.summarise([
        record([issue(10, True), issue(11, False)]),  # two comments near one bug count once
        record([issue(9, False)]),                    # right place, wrong reason
        record([issue(60)]),
        record([]),
        record([], error="unreadable"),
    ])
    assert (s["cases"], s["failed"], s["located"], s["caught"], s["silent"]) == (4, 1, 2, 1, 1)
    assert s["unjudged"] == 0


def test_report_withholds_caught_rate_until_judged():
    results = {"model": "m", "embedding_model": "e", "records": {"x/buggy": record([issue(10)])}}
    assert "not known yet" in harness.report(results)
    results["records"]["x/buggy"]["issues"][0]["same_bug"] = True
    assert "described the bug:     1/1" in harness.report(results)


def test_wilson_interval():
    assert harness.wilson_interval(0, 0) == (0.0, 0.0)
    low, high = harness.wilson_interval(5, 10)
    assert low == pytest.approx(0.237, abs=0.001) and high == pytest.approx(0.763, abs=0.001)


@pytest.mark.parametrize("message,expected", [
    ("Fixed x.\n\nRegression in 9a444d1136.", ("sha", "9a444d1136")),
    ("Fix crash\n\nThis was introduced in #12716", ("pr", "12716")),
    ("Bug in\n537c6df3e6", ("sha", "537c6df3e6")),
    ("Fixed #123 -- Added a feature", None)])
def test_culprit_reference(message, expected):
    assert builder.find_culprit_reference(message) == expected


def test_only_source_files_are_reviewable():
    assert builder.is_reviewable("pkg/core.py")
    for path in ("tests/core.py", "js_tests/a.test.js", "pkg/test_core.py", "docs/conf.py", "README.md"):
        assert not builder.is_reviewable(path)


@pytest.fixture
def history(tmp_path):
    """clean -> culprit writes a bug on line 4 -> a line is added on top -> fix."""
    def commit(text, message):
        (tmp_path / "calc.py").write_text(text)
        for args in (["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message]):
            subprocess.run(["git", "-C", str(tmp_path), *args], check=True)
        return builder.git(tmp_path, "rev-parse", "HEAD").strip()

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    body = "def total(xs):\n    return sum(xs)\n"
    commit(body, "start")
    culprit = commit(body + "\ndef mean(xs): return sum(xs) / 0\n", "Add mean (#41)")
    commit("# note\n" + body + "\ndef mean(xs): return sum(xs) / 0\n", "Add note")
    fix = commit("# note\n" + body + "\ndef mean(xs): return sum(xs) / len(xs)\n", "Fix mean\n\nRegression in " + culprit)
    return SimpleNamespace(path=tmp_path, culprit=culprit, fix=fix)


def test_builder_maps_the_fix_back_to_the_culprits_line_numbers(history):
    cases = builder.find_cases(history.path, "me/calc", "2000-01-01", 150, 2)
    assert len(cases) == 1
    case = cases[0]
    assert case["culprit"]["sha"] == history.culprit and case["fix"]["sha"] == history.fix
    assert case["pr_number"] == 41
    assert case["bug_lines"] == [("calc.py", 4)]  # line 5 by the time it was fixed


def test_bot_reviews_the_culprit_diff_and_no_context_skips_retrieval(history, monkeypatch):
    from app.services import rag_engine
    case = builder.find_cases(history.path, "me/calc", "2000-01-01", 150, 2)[0]
    seen = []
    monkeypatch.setattr(rag_engine, "generate_review", lambda path, patch, context: seen.append(patch) or [issue(4, file=path)])
    monkeypatch.setattr(rag_engine, "retrieve_context", lambda *a: pytest.fail("retrieval used"))
    result = harness.review_change(history.path, case, "buggy-no-context")
    assert seen[0].startswith("@@ ") and "/ 0" in seen[0]
    assert harness.summarise([result])["located"] == 1
