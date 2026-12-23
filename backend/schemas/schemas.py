"""
API-facing Pydantic schemas. Kept separate from app/core/models.py
(the SQLAlchemy ORM models) on purpose — the ORM shape and the API
contract are allowed to drift as the app grows, and mixing them makes
that drift error-prone.
"""

from typing import Optional, Literal
from pydantic import BaseModel

Severity = Literal["HIGH", "MEDIUM", "LOW"]


class IndexRepoRequest(BaseModel):
    full_name: str  # "owner/repo"


class AnalyzePRRequest(BaseModel):
    full_name: str
    pr_number: int


class SemanticSearchRequest(BaseModel):
    full_name: str
    query: str
    top_k: int = 5


class RepositoryOut(BaseModel):
    full_name: str
    is_indexed: bool
    chunk_count: int


class ReviewIssueOut(BaseModel):
    file: str
    line: Optional[int] = None
    severity: Severity
    issue: str
    suggestion: str
    reference: Optional[str] = None


class AnalyzePRResponse(BaseModel):
    pr_number: int
    files_changed: int
    issues_found: int
    issues: list[ReviewIssueOut]
    failed_files: list[str] = []  # not reviewed: the model's reply was unreadable


class ReviewCommentOut(BaseModel):
    id: int
    file_path: str
    line_number: Optional[int]
    severity: Severity
    issue: str
    suggestion: str
    reference_chunk: Optional[str]


class PullRequestOut(BaseModel):
    id: int
    pr_number: int
    repo_full_name: str
    status: str
    files_changed: int
    issue_count: int
    high_severity_count: int


class DashboardStatsOut(BaseModel):
    repos_indexed: int
    prs_reviewed: int
    issues_found: int
    high_severity_issues: int


class SearchResultOut(BaseModel):
    file_path: str
    symbol_name: Optional[str]
    start_line: int
    end_line: int
    snippet: str
    distance: float


class SettingsOut(BaseModel):
    """Read-only, secret-masked view of the running config — powers the
    Settings page so the frontend can show what's configured without
    ever exposing the actual token/key values."""
    llm_model: str
    embedding_model: str
    github_token_configured: bool
    groq_key_configured: bool
    webhook_secret_configured: bool
