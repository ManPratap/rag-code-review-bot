import json

import pytest

from app.services.rag_engine import (
    RetrievedContext, ReviewError, clean_issues, generate_review, number_diff_lines,
)

PATCH = """@@ -10,4 +10,4 @@ def f():
 keep
-old
+new
 tail
@@ -50,2 +50,3 @@
 a
+b
 c
\\ No newline at end of file"""
NO_CONTEXT = RetrievedContext([], [], [])


def test_diff_lines_get_new_file_numbers():
    text, commentable = number_diff_lines(PATCH)
    rows = text.splitlines()
    assert rows[1] == "    10  keep"
    assert rows[2] == "       -old"
    assert rows[3] == "    11 +new"
    assert rows[7] == "    51 +b"
    assert commentable == {10, 11, 12, 50, 51, 52}


def test_model_sees_numbered_diff_and_issue_comes_back(model_replies):
    prompts = model_replies(json.dumps({"issues": [
        {"file": "wrong.py", "line": "11", "severity": "high", "issue": "bug", "suggestion": "fix"}]}))
    assert generate_review("a.py", PATCH, NO_CONTEXT) == [
        {"file": "a.py", "line": 11, "severity": "HIGH", "issue": "bug", "suggestion": "fix", "reference": None}]
    assert "    11 +new" in prompts[0]


@pytest.mark.parametrize("line", [999, None, "about 12", [11]])
def test_line_outside_the_diff_is_dropped_but_issue_kept(line):
    assert clean_issues([{"line": line, "issue": "bug"}], "a.py", {11})[0]["line"] is None


def test_malformed_issues_are_skipped_and_bad_severity_defaults():
    raw = ["text", {"line": 11}, {"line": 11, "issue": "bug", "severity": "CRITICAL"}]
    cleaned = clean_issues(raw, "a.py", {11})
    assert len(cleaned) == 1 and cleaned[0]["severity"] == "LOW"


@pytest.mark.parametrize("reply", ["not json", "{}", "[]", None, '{"issues": "none"}'])
def test_unreadable_reply_is_an_error_not_a_clean_review(model_replies, reply):
    model_replies(reply)
    with pytest.raises(ReviewError):
        generate_review("a.py", PATCH, NO_CONTEXT)


def test_clean_diff_gives_no_issues(model_replies):
    model_replies('{"issues": []}')
    assert generate_review("a.py", PATCH, NO_CONTEXT) == []
