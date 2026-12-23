import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.core.config import settings
from app.main import app
from app.services.github_service import ChangedFile
from app.services.rag_engine import RetrievedContext, ReviewError

ISSUE = {"file": "a.py", "line": 1, "severity": "HIGH", "issue": "bug", "suggestion": "fix", "reference": None}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(routes, "clone_repo", lambda name: "/nowhere")
    monkeypatch.setattr(routes, "index_repository", lambda name, path: 3)
    monkeypatch.setattr(routes, "index_style_guide_files", lambda name, path: 0)
    monkeypatch.setattr(routes, "get_pr_changed_files", lambda name, number: [
        ChangedFile("a.py", "@@ -0,0 +1 @@\n+x", "modified"), ChangedFile("b.py", "@@ -0,0 +1 @@\n+y", "modified"),
        ChangedFile("logo.png", "", "added")])
    monkeypatch.setattr(routes, "get_pr_metadata", lambda name, number: {"title": "T", "author": "me"})
    monkeypatch.setattr(routes, "retrieve_context", lambda name, patch: RetrievedContext([], [], []))
    with TestClient(app) as test_client:
        yield test_client


def test_pr_cannot_be_reviewed_before_indexing(client):
    reply = client.post("/api/pr/analyze", json={"full_name": "me/unindexed", "pr_number": 1})
    assert reply.status_code == 400


def test_review_is_returned_and_saved_and_failed_file_is_reported(client, monkeypatch):
    def review(path, patch, context):
        if path == "b.py":
            raise ReviewError("unreadable")
        return [ISSUE]

    monkeypatch.setattr(routes, "generate_review", review)
    # No GitHub token in tests: indexing must still work without past comments.
    assert client.post("/api/repos/index", json={"full_name": "me/app"}).json()["chunks_indexed"] == 3

    body = client.post("/api/pr/analyze", json={"full_name": "me/app", "pr_number": 7}).json()
    assert body["issues"] == [ISSUE]
    assert body["failed_files"] == ["b.py"]

    saved = next(pr for pr in client.get("/api/prs").json() if pr["pr_number"] == 7)
    assert saved["status"] == "failed" and saved["high_severity_count"] == 1
    assert client.get(f"/api/pr/{saved['id']}/comments").json()[0]["issue"] == "bug"


def test_wrong_internal_token_is_rejected(client):
    reply = client.post("/api/pr/analyze", json={"full_name": "me/app", "pr_number": 1},
                        headers={"X-Internal-Token": "guess"})
    assert reply.status_code == 401


def test_webhook_checks_signature(client, monkeypatch):
    monkeypatch.setattr(settings, "github_webhook_secret", "s3cret")
    body = json.dumps({"action": "closed"}).encode()
    good = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    headers = {"X-GitHub-Event": "pull_request"}
    assert client.post("/webhook", content=body, headers=headers | {"X-Hub-Signature-256": good}).status_code == 200
    assert client.post("/webhook", content=body, headers=headers | {"X-Hub-Signature-256": "sha256=bad"}).status_code == 401
    assert client.post("/webhook", content=body, headers=headers).status_code == 401
