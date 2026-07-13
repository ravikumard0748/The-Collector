from functools import lru_cache
from pathlib import Path

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Universal Startup & Incubator Scraper"
    log_level: str = "INFO"

    crawl_timeout_seconds: int = Field(default=180, ge=30)
    crawl_wait_until: str = "domcontentloaded"
    delay_before_return_html_seconds: float = Field(default=15.0, ge=0)
    max_pages: int = Field(default=20, ge=1)
    max_depth: int = Field(default=1, ge=0)
    max_scrolls: int = Field(default=12, ge=0)
    scroll_delay_ms: int = Field(default=800, ge=0)
    max_dynamic_clicks: int = Field(default=50, ge=0)
    dynamic_stall_limit: int = Field(default=3, ge=0)
    dynamic_click_timeout_ms: int = Field(default=6000, ge=0)
    rate_limit_min_delay_seconds: float = Field(default=1.0, ge=0)
    rate_limit_max_delay_seconds: float = Field(default=3.0, ge=0)
    max_concurrent_requests: int = Field(default=2, ge=1)
    retry_count: int = Field(default=3, ge=0)
    respect_robots_txt: bool = True
    user_agent: str = "UniversalStartupIncubatorScraper/1.0 (+https://localhost)"

    # Groq (network-based LLM) settings
    groq_api_key: str = Field(default="")
    llm_model_name: str = Field(default="llama-3.1-8b-instant")
    llm_temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    llm_num_predict: int = Field(default=8192, ge=256)
    llm_chunk_size_chars: int = Field(default=6000, ge=1000)
    llm_reasoning_effort: str = Field(default="low")
    llm_inter_chunk_delay_seconds: float = Field(default=65.0, ge=0)
    llm_max_request_tokens: int = Field(default=7000, ge=1000)
    llm_fallback_models: list[str] = Field(default_factory=lambda: [
        "openai/gpt-oss-20b",
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "qwen/qwen3-32b",
    ])
    groq_fallback_api_keys: list[str] = Field(default_factory=list)

    # Ollama settings kept for backward compatibility (no longer used).
    ollama_host: HttpUrl = "http://localhost:11434"
    auto_install_ollama: bool = True
    llm_context_char_limit: int = Field(default=6000, ge=500)
    llm_timeout_seconds: int = Field(default=600, ge=30)
    llm_num_ctx: int = Field(default=8192, ge=4096)
    llm_retry_count: int = Field(default=2, ge=0)
    llm_content_token_budget: int = Field(default=3072, ge=256)

    export_directory: Path = Path("exports")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()



