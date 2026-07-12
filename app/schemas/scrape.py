from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, HttpUrl, field_validator


class ScrapeMode(str, Enum):
    startup = "startup"
    incubator = "incubator"


class ExportFormat(str, Enum):
    json = "json"
    csv = "csv"
    xlsx = "xlsx"


class ScrapeRequest(BaseModel):
    url: HttpUrl
    mode: ScrapeMode
    export_formats: list[ExportFormat] = Field(default_factory=lambda: [ExportFormat.xlsx])
    crawl_detail_pages: bool = False

    @field_validator("export_formats")
    @classmethod
    def unique_formats(cls, value: list[ExportFormat]) -> list[ExportFormat]:
        return list(dict.fromkeys(value))


class StartupRecord(BaseModel):
    startup_name: str
    city: str | None = None
    state: str | None = None
    website: str | None = None
    industry: str | None = None
    description: str | None = None
    source_url: str | None = None


class IncubatorRecord(BaseModel):
    incubator_name: str
    city: str | None = None
    state: str | None = None
    website: str | None = None
    description: str | None = None
    source_url: str | None = None


class CrawlStats(BaseModel):
    pages_visited: int = 0
    scroll_count: int = 0
    buttons_clicked: int = 0
    time_taken_seconds: float = 0


class ScrapeResponse(BaseModel):
    mode: ScrapeMode
    source_url: str
    count: int
    records: list[dict[str, Any]]
    crawl_stats: CrawlStats
    exports: dict[str, Path] = Field(default_factory=dict)
    chunk_exports: list[dict[str, Any]] = Field(default_factory=list)
