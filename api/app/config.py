"""Settings loaded from environment / .env. One place for every knob."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # Chat model (Claude API). Credentials: `ant auth login`, or ANTHROPIC_API_KEY in .env.
    anthropic_api_key: str | None = None
    model: str = "claude-opus-5-5"
    judge_model: str = "claude-opus-5-5"
    effort: str = "medium"  # low | medium | high | xhigh | max (thinking depth and token spend)
    max_tokens: int = 16000
    llm_timeout_s: float = 120.0
    use_fallbacks: bool = True  # server-side refusal fallback; set false for models without it

    # Embeddings stay local (Claude has no embeddings endpoint).
    embed_model: str = "nomic-embed-text"
    ollama_url: str = "http://localhost:11434"

    database_url: str = "postgresql://postgres:devonly@localhost:5432/parkops"

    auth_secret: str = "change-me-dev-only"
    prompt_version: str = "system_v1"

    max_compensation_cents: int = 5000
    max_input_chars: int = 4000


@lru_cache
def get_settings() -> Settings:
    return Settings()
