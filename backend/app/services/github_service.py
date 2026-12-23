"""
Thin wrapper around PyGithub + GitPython: clone repos so the analyser
can walk their files, fetch a PR's diff, and post comments back.
"""

import os
import shutil
import tempfile
from dataclasses import dataclass

import git
from github import Github, Auth

from app.core.config import settings
from app.core.logger import get_logger

logger = get_logger(__name__)

CLONE_ROOT = tempfile.gettempdir() + "/code-review-bot-repos"
CODE_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rb"}
IGNORE_DIRS = {"node_modules", ".git", "dist", "build", "__pycache__", "venv", ".venv"}


def _client() -> Github:
    if not settings.github_token:
        raise RuntimeError("GITHUB_TOKEN not set in backend/.env")
    return Github(auth=Auth.Token(settings.github_token))


def clone_repo(full_name: str) -> str:
    local_path = os.path.join(CLONE_ROOT, full_name.replace("/", "__"))
    token = settings.github_token
    clone_url = f"https://{token}@github.com/{full_name}.git" if token else f"https://github.com/{full_name}.git"

    if os.path.exists(local_path):
        try:
            git.Repo(local_path).remotes.origin.pull()
            return local_path
        except Exception as e:
            logger.warning(f"Pull failed for {full_name}, re-cloning: {e}")
            shutil.rmtree(local_path)

    os.makedirs(CLONE_ROOT, exist_ok=True)
    git.Repo.clone_from(clone_url, local_path, depth=1)
    return local_path


def walk_source_files(local_path: str) -> list[str]:
    files = []
    for root, dirs, filenames in os.walk(local_path):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
        for fn in filenames:
            if os.path.splitext(fn)[1] in CODE_EXTENSIONS:
                files.append(os.path.join(root, fn))
    return files


@dataclass
class ChangedFile:
    filename: str
    patch: str
    status: str


def get_pr_changed_files(full_name: str, pr_number: int) -> list[ChangedFile]:
    repo = _client().get_repo(full_name)
    pr = repo.get_pull(pr_number)
    return [
        ChangedFile(filename=f.filename, patch=f.patch or "", status=f.status)
        for f in pr.get_files()
    ]


def get_pr_metadata(full_name: str, pr_number: int) -> dict:
    repo = _client().get_repo(full_name)
    pr = repo.get_pull(pr_number)
    return {"title": pr.title, "author": pr.user.login}


def post_review_comment(full_name: str, pr_number: int, file_path: str, line: int, body: str):
    repo = _client().get_repo(full_name)
    pr = repo.get_pull(pr_number)
    commit = list(pr.get_commits())[-1]
    pr.create_review_comment(body=body, commit=commit, path=file_path, line=line)


def fetch_past_review_comments(full_name: str, limit_prs: int = 30) -> list[dict]:
    """Pulls review comments off the most recently closed PRs — used to
    populate the review_history collection so the bot can reference
    precedent instead of only raw code similarity."""
    repo = _client().get_repo(full_name)
    out = []
    closed_prs = repo.get_pulls(state="closed", sort="updated", direction="desc")
    for pr in closed_prs[:limit_prs]:  # slice lazily: list() would download every closed PR
        for c in pr.get_review_comments():
            out.append({
                "id": f"pr{pr.number}-comment{c.id}",
                "body": c.body,
                "file_path": c.path,
                "verdict": "unknown",
            })
    return out
