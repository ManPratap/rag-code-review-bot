from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database.db import init_db
from app.api import routes as api_routes
from app.github_webhook import router as webhook_router
from app.core.logger import get_logger

logger = get_logger(__name__)

app = FastAPI(title="Retrieval-Augmented Code Review Bot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # Vite dev server
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_routes.router)
app.include_router(webhook_router)  # Path B — see app/github_webhook.py


@app.on_event("startup")
def on_startup():
    init_db()
    logger.info("Backend started, database ready")


@app.get("/health")
def health():
    return {"status": "ok"}
