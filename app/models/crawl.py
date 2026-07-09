from pydantic import BaseModel, Field


class CrawledPage(BaseModel):
    url: str
    markdown: str = ""
    html: str = ""
    text: str = ""
    links: list[str] = Field(default_factory=list)


class CrawlResult(BaseModel):
    pages: list[CrawledPage]
    pages_visited: int = 0
    scroll_count: int = 0
    buttons_clicked: int = 0
    time_taken_seconds: float = 0
