"""
SQLAlchemy ORM models — the persistent record of repos, PRs, and the
issues the bot found. This is what powers the Reviews page in the
frontend and what the eval harness reads back to score itself.
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()


class Repository(Base):
    __tablename__ = "repositories"

    id = Column(Integer, primary_key=True)
    full_name = Column(String, unique=True, index=True)  # "owner/repo"
    indexed_at = Column(DateTime, nullable=True)
    is_indexed = Column(Boolean, default=False)
    chunk_count = Column(Integer, default=0)

    pull_requests = relationship("PullRequest", back_populates="repository")


class PullRequest(Base):
    __tablename__ = "pull_requests"

    id = Column(Integer, primary_key=True)
    repository_id = Column(Integer, ForeignKey("repositories.id"))
    pr_number = Column(Integer)
    title = Column(String, default="")
    author = Column(String, default="")
    status = Column(String, default="pending")  # pending | reviewed | failed
    files_changed = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)

    repository = relationship("Repository", back_populates="pull_requests")
    comments = relationship("ReviewComment", back_populates="pull_request")


class ReviewComment(Base):
    __tablename__ = "review_comments"

    id = Column(Integer, primary_key=True)
    pull_request_id = Column(Integer, ForeignKey("pull_requests.id"))
    file_path = Column(String)
    line_number = Column(Integer, nullable=True)
    severity = Column(String)  # HIGH | MEDIUM | LOW
    issue = Column(Text)
    suggestion = Column(Text)
    reference_chunk = Column(Text, nullable=True)
    posted_to_github = Column(Boolean, default=False)
    human_verdict = Column(String, nullable=True)  # accepted | dismissed | null

    pull_request = relationship("PullRequest", back_populates="comments")
