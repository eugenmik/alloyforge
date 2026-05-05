"""Application configuration."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """All app settings, loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- App ---
    app_name: str = "AlloyForge"
    debug: bool = True
    api_prefix: str = "/api"

    # --- Database ---
    db_user: str = "alloyforge"
    db_password: str = ""  # MUST be set via DB_PASSWORD env var
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "alloyforge"
    db_echo: bool = False

    @property
    def database_url_async(self) -> str:
        return (
            f"postgresql+asyncpg://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    @property
    def database_url_sync(self) -> str:
        # for Alembic
        return (
            f"postgresql+psycopg2://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    # --- LLM ---
    deepseek_api_key: str = Field(default="", description="DeepSeek API key")
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-chat"

    # --- Embeddings ---
    embedding_model: str = "BAAI/bge-m3"
    embedding_device: str = "cpu"  # set to "cuda" if GPU available
    embedding_dim: int = 1024

    # --- RAG ---
    rag_chunk_size: int = 800
    rag_chunk_overlap: int = 100
    rag_top_k: int = 8

    # --- Paths ---
    data_dir: Path = PROJECT_ROOT / "data"
    markdown_dir: Path = PROJECT_ROOT / "data" / "markdown"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
