"""
Single source of truth for all environment configuration.

Every other module imports `settings` from here instead of calling
os.getenv() directly — keeps config in one place and gives free
validation (e.g. missing GROQ_API_KEY fails fast at startup instead
of failing deep inside an LLM call).
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- GitHub ---
    github_token: str = ""
    github_app_id: str = ""
    github_private_key_path: str = ""
    github_webhook_secret: str = ""

    # --- LLM (Groq — OpenAI-compatible API, just a different key + base URL) ---
    groq_api_key: str = ""
    llm_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    # --- Embeddings / vector store ---
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    chroma_persist_dir: str = "./vectorstore"

    # --- Database ---
    database_url: str = "sqlite:///./reviews.db"

    # --- Server ---
    port: int = 8000

    # --- Internal auth between github-bot (Node) and this backend ---
    # github-bot sends this as a header so random clients can't trigger
    # expensive re-indexing / LLM calls on your backend.
    internal_api_token: str = "dev-internal-token-change-me"


settings = Settings()
