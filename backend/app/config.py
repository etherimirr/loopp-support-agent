"""Runtime configuration, read once from environment variables."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

# USD per 1M tokens (input, output). Override with PRICE_TABLE_JSON.
DEFAULT_PRICES = {
    "claude-sonnet-5-5": [2.00, 10.00],
    "claude-opus-5-5": [4.00, 20.00],
    "claude-haiku-5-5": [0.10, 0.50],
    "mock-llm": [0.0, 0.0],
}


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _float(name: str, default: float) -> float:
    v = os.getenv(name)
    return float(v) if v not in (None, "") else default


@dataclass
class Settings:
    # LLM
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "auto"))  # auto|anthropic|mock
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "claude-sonnet-5-5"))
    llm_effort: str = field(default_factory=lambda: os.getenv("LLM_EFFORT", "low"))
    llm_ttft_timeout_s: float = field(default_factory=lambda: _float("LLM_TTFT_TIMEOUT_S", 8.0))
    llm_total_timeout_s: float = field(default_factory=lambda: _float("LLM_TOTAL_TIMEOUT_S", 30.0))
    llm_max_retries: int = field(default_factory=lambda: int(os.getenv("LLM_MAX_RETRIES", "2")))
    llm_backoff_base_s: float = field(default_factory=lambda: _float("LLM_BACKOFF_BASE_S", 0.4))
    llm_sim_timeout_s: float = field(default_factory=lambda: _float("LLM_SIM_TIMEOUT_S", 1.2))
    llm_refusal_fallback: bool = field(default_factory=lambda: _bool("LLM_REFUSAL_FALLBACK", True))
    # Retrieval
    embeddings: str = field(default_factory=lambda: os.getenv("EMBEDDINGS", "auto"))  # auto|fastembed|hash
    embed_model: str = field(default_factory=lambda: os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5"))
    qdrant_url: str = field(default_factory=lambda: os.getenv("QDRANT_URL", ""))
    qdrant_api_key: str = field(default_factory=lambda: os.getenv("QDRANT_API_KEY", ""))
    qdrant_collection: str = field(default_factory=lambda: os.getenv("QDRANT_COLLECTION", "nimbus_policies"))
    retrieval_top_k: int = field(default_factory=lambda: int(os.getenv("RETRIEVAL_TOP_K", "4")))
    # Empty means "use the calibrated default for the active embedder".
    retrieval_min_score: str = field(default_factory=lambda: os.getenv("RETRIEVAL_MIN_SCORE", ""))
    min_query_coverage: float = field(default_factory=lambda: _float("MIN_QUERY_COVERAGE", 0.5))
    grounding_min_overlap: float = field(default_factory=lambda: _float("GROUNDING_MIN_OVERLAP", 0.5))
    # Tools / resilience
    tool_timeout_s: float = field(default_factory=lambda: _float("TOOL_TIMEOUT_S", 2.0))
    tool_max_attempts: int = field(default_factory=lambda: int(os.getenv("TOOL_MAX_ATTEMPTS", "3")))
    tool_backoff_base_s: float = field(default_factory=lambda: _float("TOOL_BACKOFF_BASE_S", 0.25))
    random_tool_failure_rate: float = field(default_factory=lambda: _float("RANDOM_TOOL_FAILURE_RATE", 0.0))
    tool_latency_ms: int = field(default_factory=lambda: int(os.getenv("TOOL_LATENCY_MS", "180")))
    mock_token_delay_s: float = field(default_factory=lambda: _float("MOCK_TOKEN_DELAY_S", 0.018))
    # Rate limiting: token bucket per session
    rate_limit_capacity: int = field(default_factory=lambda: int(os.getenv("RATE_LIMIT_CAPACITY", "8")))
    rate_limit_refill_per_s: float = field(default_factory=lambda: _float("RATE_LIMIT_REFILL_PER_S", 0.2))
    request_timeout_s: float = field(default_factory=lambda: _float("REQUEST_TIMEOUT_S", 60.0))
    # Sessions
    session_store_path: str = field(default_factory=lambda: os.getenv("SESSION_STORE_PATH", ""))
    cors_origins: str = field(default_factory=lambda: os.getenv("CORS_ORIGINS", "http://localhost:3000"))
    kb_dir: Path = field(default_factory=lambda: Path(os.getenv("KB_DIR", str(BASE_DIR / "kb"))))
    prices: dict = field(default_factory=lambda: {**DEFAULT_PRICES, **json.loads(os.getenv("PRICE_TABLE_JSON", "{}") or "{}")})

    @property
    def anthropic_key_present(self) -> bool:
        return bool(os.getenv("ANTHROPIC_API_KEY"))

    @property
    def use_real_llm(self) -> bool:
        if self.llm_provider == "mock":
            return False
        if self.llm_provider == "anthropic":
            return True
        return self.anthropic_key_present


settings = Settings()


def reload_settings() -> Settings:
    """Used by tests to re-read env vars."""
    global settings
    settings = Settings()
    return settings
