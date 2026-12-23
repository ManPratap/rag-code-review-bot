"""Runs without network, API keys or the real embedding model."""

import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BACKEND), str(BACKEND / "scripts")]

# Settings are read at import time, so point them at throwaway storage first.
_storage = tempfile.mkdtemp(prefix="review-bot-tests-")
os.environ.update({
    "CHROMA_PERSIST_DIR": f"{_storage}/vectors",
    "DATABASE_URL": f"sqlite:///{_storage}/test.db",
    "GROQ_API_KEY": "", "GITHUB_TOKEN": "", "GITHUB_WEBHOOK_SECRET": "",
    "INTERNAL_API_TOKEN": "test-token",
})

import pytest  # noqa: E402


class WordCountEmbedding:
    """Stand-in embedding: texts that share words end up close together."""

    def __init__(self):
        self.embedded = []

    def __call__(self, input):
        self.embedded.extend(input)
        vectors = []
        for text in input:
            vector = [0.01] * 64
            for word in text.replace("(", " ").replace(")", " ").split():
                vector[sum(map(ord, word)) % 64] += 1.0
            vectors.append(vector)
        return vectors


@pytest.fixture
def embedder(monkeypatch):
    from app.services import vector_store

    fake = WordCountEmbedding()
    monkeypatch.setattr(vector_store, "_embed_fn", lambda: fake)
    return fake


@pytest.fixture
def model_replies(monkeypatch):
    """Makes the LLM return the given text; returns the prompts it was sent."""
    from types import SimpleNamespace as NS
    from app.services import rag_engine

    def install(text):
        prompts = []

        def create(**kwargs):
            prompts.append(kwargs["messages"][-1]["content"])
            return NS(choices=[NS(message=NS(content=text))])

        monkeypatch.setattr(rag_engine, "client", NS(chat=NS(completions=NS(create=create))))
        return prompts

    return install
