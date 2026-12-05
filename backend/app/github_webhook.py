"""
Optional: receive GitHub webhooks directly in FastAPI instead of via
the Node `github-bot` service.

You only need ONE of these two paths active on your actual GitHub App's
webhook URL — running both against the same repo will post duplicate
comments:

  Path A (recommended, matches the intended architecture):
    GitHub -> github-bot (Node, port 3001) -> calls this backend's
    /api/pr/analyze -> github-bot posts the comments via Octokit.

  Path B (simpler, one less service to run):
    GitHub -> this route directly -> analyzes in-process -> posts
    comments itself using app.services.github_service.

This file implements Path B. It's here so you can run the whole thing
with just the backend if you don't want to stand up github-bot at all.
See README "Two ways to receive webhooks" for how to point GitHub at
whichever one you pick.
"""

import hashlib
import hmac

from fastapi import APIRouter, Request, HTTPException

from app.core.config import settings
from app.core.logger import get_logger
from app.api.routes import analyze_pr
from schemas.schemas import AnalyzePRRequest
from database.db import SessionLocal
from app.services.github_service import post_review_comment

router = APIRouter(tags=["webhook"])
logger = get_logger(__name__)


def _verify_signature(payload_body: bytes, signature_header: str) -> bool:
    if not settings.github_webhook_secret:
        return True  # skipped in local dev if no secret is configured
    if not signature_header:
        return False
    expected = "sha256=" + hmac.new(
        settings.github_webhook_secret.encode(), payload_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


@router.post("/webhook")
async def github_webhook(request: Request):
    payload_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")

    if not _verify_signature(payload_body, signature):
        raise HTTPException(401, "Invalid webhook signature")

    event = request.headers.get("X-GitHub-Event", "")
    payload = await request.json()

    if event == "pull_request" and payload.get("action") in ("opened", "synchronize"):
        full_name = payload["repository"]["full_name"]
        pr_number = payload["pull_request"]["number"]
        logger.info(f"Webhook: reviewing {full_name}#{pr_number}")

        db = SessionLocal()
        try:
            result = analyze_pr(AnalyzePRRequest(full_name=full_name, pr_number=pr_number), db)
            for issue in result.issues:
                if issue.line is not None:
                    try:
                        post_review_comment(
                            full_name, pr_number, issue.file, issue.line,
                            f"**[{issue.severity}]** {issue.issue}\n\nSuggestion: {issue.suggestion}",
                        )
                    except Exception as e:
                        logger.error(f"Failed to post comment on {issue.file}:{issue.line}: {e}")
        finally:
            db.close()

        return {"status": "reviewed"}

    return {"status": "ignored", "event": event}
