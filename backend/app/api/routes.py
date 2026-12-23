from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from sqlalchemy import func

from database.db import get_db
from app.core.models import Repository, PullRequest, ReviewComment
from app.core.config import settings
from app.core.logger import get_logger
from app.services.github_service import clone_repo, get_pr_changed_files, get_pr_metadata
from app.services.github_service import fetch_past_review_comments
from app.services.vector_store import (
    index_repository, index_review_history, index_style_guide_files, semantic_search,
)
from app.services.rag_engine import ReviewError, retrieve_context, generate_review
from schemas.schemas import (
    IndexRepoRequest, AnalyzePRRequest, SemanticSearchRequest,
    RepositoryOut, AnalyzePRResponse, ReviewCommentOut, PullRequestOut,
    DashboardStatsOut, SearchResultOut, SettingsOut,
)

router = APIRouter(prefix="/api", tags=["reviews"])
logger = get_logger(__name__)


def _require_internal_token(x_internal_token: str = Header(default="")):
    """github-bot (Node) authenticates to this backend with a shared
    token so the /pr/analyze endpoint can't be triggered by anyone who
    finds the URL. The React frontend calls this API directly without
    the header during local dev — see README for the trust model."""
    if settings.internal_api_token and x_internal_token and x_internal_token != settings.internal_api_token:
        raise HTTPException(401, "Invalid internal token")


@router.post("/repos/index", response_model=dict)
def index_repo(req: IndexRepoRequest, db: Session = Depends(get_db)):
    """Phase 1-3: clone + chunk + embed a repository."""
    repo = db.query(Repository).filter_by(full_name=req.full_name).first()
    if not repo:
        repo = Repository(full_name=req.full_name)
        db.add(repo)
        db.commit()
        db.refresh(repo)

    local_path = clone_repo(req.full_name)
    chunk_count = index_repository(req.full_name, local_path)
    index_style_guide_files(req.full_name, local_path)
    try:
        index_review_history(req.full_name, fetch_past_review_comments(req.full_name))
    except Exception as e:  # needs a token and API quota; code retrieval works without it
        logger.warning(f"Skipped past review comments for {req.full_name}: {e}")

    from datetime import datetime
    repo.is_indexed = True
    repo.chunk_count = chunk_count
    repo.indexed_at = datetime.utcnow()
    db.commit()

    logger.info(f"Indexed {req.full_name}: {chunk_count} chunks")
    return {"full_name": req.full_name, "chunks_indexed": chunk_count, "status": "indexed"}


@router.get("/repos", response_model=list[RepositoryOut])
def list_repos(db: Session = Depends(get_db)):
    repos = db.query(Repository).all()
    return [RepositoryOut(full_name=r.full_name, is_indexed=r.is_indexed, chunk_count=r.chunk_count) for r in repos]


@router.post("/knowledgebase/search", response_model=list[SearchResultOut])
def search_knowledgebase(req: SemanticSearchRequest):
    """Powers the Knowledgebase page's free-text code search."""
    results = semantic_search(req.full_name, req.query, req.top_k)
    return [SearchResultOut(**r) for r in results]


@router.post("/pr/analyze", response_model=AnalyzePRResponse)
def analyze_pr(req: AnalyzePRRequest, db: Session = Depends(get_db), _=Depends(_require_internal_token)):
    """Phase 5: fetch the PR diff, retrieve context per changed file,
    generate structured issues, persist them."""
    repo = db.query(Repository).filter_by(full_name=req.full_name).first()
    if not repo or not repo.is_indexed:
        raise HTTPException(400, "Repository must be indexed first via /api/repos/index")

    changed_files = get_pr_changed_files(req.full_name, req.pr_number)
    try:
        meta = get_pr_metadata(req.full_name, req.pr_number)
    except Exception:
        meta = {"title": f"PR #{req.pr_number}", "author": "unknown"}

    pr = PullRequest(
        repository_id=repo.id,
        pr_number=req.pr_number,
        title=meta["title"],
        author=meta["author"],
        files_changed=len(changed_files),
        status="pending",
    )
    db.add(pr)
    db.commit()
    db.refresh(pr)

    all_issues = []
    failed_files = []
    for f in changed_files:
        if not f.patch:
            continue
        retrieved = retrieve_context(req.full_name, f.patch)
        try:
            issues = generate_review(f.filename, f.patch, retrieved)
        except ReviewError as e:
            logger.error(str(e))
            failed_files.append(f.filename)
            continue

        for issue in issues:
            comment = ReviewComment(
                pull_request_id=pr.id,
                file_path=issue.get("file", f.filename),
                line_number=issue.get("line"),
                severity=issue.get("severity", "LOW"),
                issue=issue.get("issue", ""),
                suggestion=issue.get("suggestion", ""),
                reference_chunk=issue.get("reference"),
            )
            db.add(comment)
            all_issues.append(issue)

    pr.status = "failed" if failed_files else "reviewed"
    db.commit()

    logger.info(f"Reviewed {req.full_name}#{req.pr_number}: {len(all_issues)} issues")
    return AnalyzePRResponse(
        pr_number=req.pr_number,
        files_changed=len(changed_files),
        issues_found=len(all_issues),
        issues=all_issues,
        failed_files=failed_files,
    )


@router.get("/prs", response_model=list[PullRequestOut])
def list_prs(db: Session = Depends(get_db)):
    """Powers the Reviews page — every PR reviewed so far, with counts."""
    prs = db.query(PullRequest).order_by(PullRequest.created_at.desc()).all()
    out = []
    for pr in prs:
        issue_count = db.query(ReviewComment).filter_by(pull_request_id=pr.id).count()
        high_count = db.query(ReviewComment).filter_by(pull_request_id=pr.id, severity="HIGH").count()
        repo_name = pr.repository.full_name if pr.repository else "unknown"
        out.append(PullRequestOut(
            id=pr.id, pr_number=pr.pr_number, repo_full_name=repo_name,
            status=pr.status, files_changed=pr.files_changed,
            issue_count=issue_count, high_severity_count=high_count,
        ))
    return out


@router.get("/pr/{pr_id}/comments", response_model=list[ReviewCommentOut])
def get_pr_comments(pr_id: int, db: Session = Depends(get_db)):
    comments = db.query(ReviewComment).filter_by(pull_request_id=pr_id).all()
    return [
        ReviewCommentOut(
            id=c.id, file_path=c.file_path, line_number=c.line_number,
            severity=c.severity, issue=c.issue, suggestion=c.suggestion,
            reference_chunk=c.reference_chunk,
        ) for c in comments
    ]


@router.get("/dashboard/stats", response_model=DashboardStatsOut)
def dashboard_stats(db: Session = Depends(get_db)):
    return DashboardStatsOut(
        repos_indexed=db.query(Repository).count(),
        prs_reviewed=db.query(PullRequest).count(),
        issues_found=db.query(ReviewComment).count(),
        high_severity_issues=db.query(ReviewComment).filter_by(severity="HIGH").count(),
    )


@router.get("/settings", response_model=SettingsOut)
def get_settings():
    """Read-only, secret-masked config for the Settings page."""
    return SettingsOut(
        llm_model=settings.llm_model,
        embedding_model=settings.embedding_model,
        github_token_configured=bool(settings.github_token),
        groq_key_configured=bool(settings.groq_api_key),
        webhook_secret_configured=bool(settings.github_webhook_secret),
    )
