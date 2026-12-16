"""Central settings, read once from environment / .env.

Every external integration checks its own key here; a missing key means
"skip or mock", never a crash.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class Settings:
    root: Path = ROOT
    data_dir: Path = field(default_factory=lambda: Path(_get("JOBPILOT_DATA_DIR", str(ROOT / "data"))))
    llm_provider: str = field(default_factory=lambda: _get("LLM_PROVIDER", "mock").lower() or "mock")
    llm_model: str = field(default_factory=lambda: _get("LLM_MODEL"))
    anthropic_key: str = field(default_factory=lambda: _get("ANTHROPIC_API_KEY"))
    openai_key: str = field(default_factory=lambda: _get("OPENAI_API_KEY"))
    groq_key: str = field(default_factory=lambda: _get("GROQ_API_KEY"))
    gemini_key: str = field(default_factory=lambda: _get("GEMINI_API_KEY"))
    ollama_url: str = field(default_factory=lambda: _get("OLLAMA_BASE_URL", "http://localhost:11434"))
    adzuna_id: str = field(default_factory=lambda: _get("ADZUNA_APP_ID"))
    adzuna_key: str = field(default_factory=lambda: _get("ADZUNA_APP_KEY"))
    jooble_key: str = field(default_factory=lambda: _get("JOOBLE_API_KEY"))
    offline: bool = field(default_factory=lambda: _get("JOBPILOT_OFFLINE", "0") == "1")
    embeddings: str = field(default_factory=lambda: _get("EMBEDDINGS", "auto").lower())
    st_model: str = field(default_factory=lambda: _get("ST_MODEL", "all-MiniLM-L6-v2"))
    http_contact: str = field(default_factory=lambda: _get("HTTP_CONTACT"))
    google_client_id: str = field(default_factory=lambda: _get("GOOGLE_CLIENT_ID"))
    google_client_secret: str = field(default_factory=lambda: _get("GOOGLE_CLIENT_SECRET"))
    port: int = field(default_factory=lambda: int(_get("PORT", "8000") or 8000))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "jobpilot.db"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def user_agent(self) -> str:
        ua = "JobPilot/1.0 (personal job-search assistant)"
        return f"{ua} {self.http_contact}" if self.http_contact else ua


settings = Settings()


def reload() -> Settings:
    """Re-read env (used by tests)."""
    global settings
    settings = Settings()
    return settings
