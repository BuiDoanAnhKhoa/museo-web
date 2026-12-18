from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore")
    database_url: str = ""
    postgres_host: str = "localhost"
    postgres_user: str = "museum"
    postgres_password: str = "museum_dev"
    postgres_db: str = "museum"
    dataset_dir: Path = Path(__file__).resolve().parents[3] / "Dataset"
    admin_api_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    dut_ai_api_key: str = ""
    dut_ai_base_url: str = "https://textembedding.dutai.io.vn"
    rag_chunk_size_tokens: int = 500
    rag_chunk_overlap_tokens: int = 80
    rag_embedding_include_context: bool = True
    rag_hybrid_alpha: float = 0.7
    rag_min_rerank_score: float = 0.05
    rag_enable_rerank: bool = True
    rag_rerank_candidates: int = 5
    rag_rerank_max_chars: int = 900
    rag_answer_cache_ttl_seconds: int = 1800
    rag_service_url: str = ""
    rag_timeout_seconds: int = 35
    chat_rate_limit_per_minute: int = 15
    ai_timeout_seconds: int = 20
    cors_origins: list[str] = []

    @model_validator(mode="after")
    def configure_database_url(self):
        if not self.database_url:
            self.database_url = URL.create("postgresql+psycopg", username=self.postgres_user,
                password=self.postgres_password, host=self.postgres_host, port=5432,
                database=self.postgres_db).render_as_string(hide_password=False)
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
