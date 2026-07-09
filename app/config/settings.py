from functools import lru_cache
from pathlib import Path

from pydantic import Field, HttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Universal Startup & Incubator Scraper"
    log_level: str = "INFO"

    crawl_timeout_seconds: int = Field(default=60, ge=5)
    crawl_wait_until: str = "domcontentloaded"
    delay_before_return_html_seconds: float = Field(default=3.0, ge=0)
    max_pages: int = Field(default=20, ge=1)
    max_depth: int = Field(default=1, ge=0)
    max_scrolls: int = Field(default=12, ge=0)
    scroll_delay_ms: int = Field(default=800, ge=0)
    rate_limit_min_delay_seconds: float = Field(default=1.0, ge=0)
    rate_limit_max_delay_seconds: float = Field(default=3.0, ge=0)
    max_concurrent_requests: int = Field(default=2, ge=1)
    retry_count: int = Field(default=3, ge=0)
    respect_robots_txt: bool = True
    user_agent: str = "UniversalStartupIncubatorScraper/1.0 (+https://localhost)"

    ollama_host: HttpUrl = "http://localhost:11434"
    llm_model_name: str = "llama3:8b"
    auto_install_ollama: bool = True
    llm_context_char_limit: int = Field(default=6000, ge=500)
    llm_timeout_seconds: int = Field(default=300, ge=30)
    llm_num_ctx: int = Field(default=4096, ge=2048)
    llm_num_predict: int = Field(default=1024, ge=256)
    llm_retry_count: int = Field(default=2, ge=0)
    llm_content_token_budget: int = Field(default=3072, ge=256)

    export_directory: Path = Path("exports")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()



