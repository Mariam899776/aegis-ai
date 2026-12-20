"""Application configuration.

Every value is read from the environment (prefix ``AEGIS_``) or from a local
``.env`` file. Nothing secret has a working default: the application refuses to
start in a non-development environment when a required secret is missing, and
``.env.example`` documents every key.

Two deployment modes exist, and they differ only in which infrastructure
backends are wired behind the same interfaces:

``full``
    PostgreSQL + Qdrant + Neo4j + Redis + Celery. This is what
    ``docker-compose.yml`` starts and what the project is designed around.

``demo``
    PostgreSQL only (Neon free tier in the hosted deployment), with pgvector
    and Postgres full-text search replacing Qdrant and with the knowledge graph
    served from relational tables instead of Neo4j. Capabilities that cannot be
    provided are reported as disabled by ``/api/v1/system/info`` rather than
    being faked.
"""

from __future__ import annotations

import os
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Environment(str, Enum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class DeploymentMode(str, Enum):
    """Which infrastructure backends are available."""

    FULL = "full"
    DEMO = "demo"


class VectorBackend(str, Enum):
    QDRANT = "qdrant"
    PGVECTOR = "pgvector"


class GraphBackend(str, Enum):
    NEO4J = "neo4j"
    RELATIONAL = "relational"


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEGIS_DB_", extra="ignore")

    url: str = "postgresql+psycopg://aegis:aegis@localhost:5432/aegis"
    pool_size: int = 10
    max_overflow: int = 20
    pool_timeout_seconds: int = 30
    pool_recycle_seconds: int = 1800
    echo: bool = False

    @field_validator("url")
    @classmethod
    def _require_postgres(cls, value: str) -> str:
        if not value.startswith("postgresql"):
            raise ValueError("AEGIS_DB_URL must be a PostgreSQL SQLAlchemy URL")
        return value

    @property
    def safe_url(self) -> str:
        """Connection URL with the password removed, safe for logs and API output."""
        from sqlalchemy.engine import make_url

        try:
            return make_url(self.url).render_as_string(hide_password=True)
        except Exception:  # pragma: no cover - defensive, malformed URL
            return "<invalid database url>"


class RedisSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEGIS_REDIS_", extra="ignore")

    url: str = "redis://localhost:6379/0"
    enabled: bool = True


class QdrantSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEGIS_QDRANT_", extra="ignore")

    url: str = "http://localhost:6333"
    api_key: SecretStr | None = None
    collection_prefix: str = "aegis"


class Neo4jSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEGIS_NEO4J_", extra="ignore")

    uri: str = "bolt://localhost:7687"
    user: str = "neo4j"
    password: SecretStr = SecretStr("")
    database: str = "neo4j"


class SecuritySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AEGIS_SECURITY_", extra="ignore")

    jwt_secret: SecretStr = SecretStr("")
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 14
    password_min_length: int = 12
    login_rate_limit_per_minute: int = 5
    max_upload_bytes: int = 50 * 1024 * 1024


class Settings(BaseSettings):
    """Root settings object. Instantiate through :func:`get_settings`."""

    model_config = SettingsConfigDict(
        env_prefix="AEGIS_",
        env_file=(BASE_DIR / ".env", BASE_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AEGIS AI"
    app_version: str = "0.1.0"
    environment: Environment = Environment.DEVELOPMENT
    deployment_mode: DeploymentMode = DeploymentMode.FULL
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_json: bool = True

    # NoDecode keeps a comma-separated env value out of the JSON parser, so
    # AEGIS_CORS_ORIGINS=https://a.example.com,https://b.example.com works.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    db: DatabaseSettings = Field(default_factory=DatabaseSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    qdrant: QdrantSettings = Field(default_factory=QdrantSettings)
    neo4j: Neo4jSettings = Field(default_factory=Neo4jSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)

    # Ingestion.
    storage_root: str = str(BASE_DIR / ".data" / "storage")
    #: Languages passed to Tesseract. A pack that is not installed is dropped at
    #: run time with a warning, so a deployment without the Arabic pack still works.
    ocr_languages: str = "eng+ara"
    #: Run ingestion in the request/worker thread instead of a background pool.
    #: Tests set this so the pipeline is deterministic; demo mode uses the pool.
    ingestion_inline: bool = False

    # Retrieval defaults. Tunable per request in later milestones; recorded here
    # so experiments and evaluation runs are reproducible.
    chunk_strategy: str = "structure_aware"
    chunk_size_tokens: int = 512
    chunk_overlap_tokens: int = 64
    #: Approximate characters per token, used to translate the token budget into
    #: the character budget the chunkers work in.
    chars_per_token: int = 4
    embedding_revision: str | None = None
    #: Where chunk vectors live. Unset means "decide from the deployment mode":
    #: Qdrant in full mode, PostgreSQL in demo mode. Tests set it explicitly so a
    #: run never depends on a service being absent.
    vector_backend_override: VectorBackend | None = None
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str = "BAAI/bge-reranker-base"
    retrieval_top_k_dense: int = 40
    retrieval_top_k_sparse: int = 40
    #: dense | hybrid | hybrid_rerank. Hybrid fuses dense and lexical ranks with
    #: reciprocal rank fusion; hybrid_rerank then reorders the fused candidates
    #: with a cross-encoder.
    #:
    #: The default is the mode that measured best on the 63-document corpus, not the
    #: cheapest: recall@1 0.792 against 0.547 for hybrid and 0.462 for dense, at
    #: about 1.1 s per query instead of 30 ms. See docs/RETRIEVAL.md for the table
    #: and for what the latency buys. If that trade is wrong for a deployment, it is
    #: one setting.
    retrieval_mode: str = "hybrid_rerank"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    rerank_candidates: int = 20
    #: Cosine similarity below which a query is reported as unanswerable. bge-small
    #: puts unrelated text around 0.3-0.4 and a real match well above 0.55 on this
    #: corpus; the floor is set from the measured benchmark, not guessed.
    retrieval_min_score: float = 0.45
    #: Share of a question's content words a sentence must contain before it can be
    #: quoted as an answer. Measured on the synthetic corpus: a sentence that
    #: answers the question usually covers most of its terms, and a sentence that
    #: merely shares a word or two does not.
    answer_min_coverage: float = 0.34
    answer_max_claims: int = 3
    #: Agentic retrieval (Milestone 8). The retry bound is the promise the run makes:
    #: at most this many rewrites before it abstains. The latency budget is checked
    #: after every node, and a run that passes it abstains rather than finishing late.
    agent_max_retries: int = 2
    agent_latency_budget_ms: int = 20000
    #: Top score a run needs before it treats the evidence as relevant. Above the
    #: retrieval floor on purpose: retrieval says "this might be about it", the agent
    #: asks "is this enough to answer from".
    agent_relevance_floor: float = 0.55
    agent_top_k: int = 12

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.environment in (Environment.STAGING, Environment.PRODUCTION)

    @property
    def vector_backend(self) -> VectorBackend:
        if self.vector_backend_override is not None:
            return self.vector_backend_override
        if self.deployment_mode is DeploymentMode.DEMO:
            return VectorBackend.PGVECTOR
        return VectorBackend.QDRANT

    @property
    def graph_backend(self) -> GraphBackend:
        if self.deployment_mode is DeploymentMode.DEMO:
            return GraphBackend.RELATIONAL
        return GraphBackend.NEO4J

    def validate_runtime(self) -> None:
        """Fail fast on a configuration that cannot serve the chosen mode."""
        problems: list[str] = []
        if self.is_production and not self.security.jwt_secret.get_secret_value():
            problems.append("AEGIS_SECURITY_JWT_SECRET must be set outside development")
        if self.is_production and self.debug:
            problems.append("AEGIS_DEBUG must be false outside development")
        if self.deployment_mode is DeploymentMode.FULL and not self.redis.enabled:
            problems.append("AEGIS_REDIS_ENABLED must be true in full deployment mode")
        if problems:
            raise RuntimeError("Invalid configuration: " + "; ".join(problems))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_runtime()
    return settings


def reset_settings_cache() -> None:
    """Used by tests that patch the environment."""
    get_settings.cache_clear()
    os.environ.pop("AEGIS_OVERRIDE_SENTINEL", None)
