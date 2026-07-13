import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config.settings import settings

logger = logging.getLogger(__name__)


class CrawlMonitor:
    """Real-time tracker for crawler and extractor progress."""

    def __init__(self, status_file: Path | None = None) -> None:
        self.status_file = status_file or settings.export_directory / "crawl_status.json"
        self._lock = asyncio.Lock()
        self.reset()

    def reset(self) -> None:
        self.source_url: str = ""
        self.mode: str = ""
        self.status: str = "idle"
        self.phase: str = ""
        self.current_page_url: str = ""
        self.pages_visited: int = 0
        self.total_pages_estimate: int = 0
        self.total_clicks: int = 0
        self.total_scrolls: int = 0
        self.current_chunk: int = 0
        self.total_chunks: int = 0
        self.chunk_records_so_far: int = 0
        self.error: str = ""
        self.started_at: str = ""
        self.updated_at: str = ""
        self.page_history: list[dict[str, Any]] = []
        self._page_start_times: dict[str, str] = {}

    async def start_crawl(self, url: str, mode: str) -> None:
        async with self._lock:
            self.reset()
            self.source_url = url
            self.mode = mode
            self.status = "crawling"
            self.phase = "crawl"
            self.started_at = datetime.utcnow().isoformat()
            self.updated_at = self.started_at
            await self._write()

    async def page_start(self, url: str) -> None:
        async with self._lock:
            self.current_page_url = url
            self._page_start_times[url] = datetime.utcnow().isoformat()
            self.updated_at = datetime.utcnow().isoformat()
            await self._write()

    async def page_complete(self, url: str, clicks: int = 0, scrolls: int = 0, content_chars: int = 0) -> None:
        async with self._lock:
            self.pages_visited += 1
            self.total_clicks += clicks
            self.total_scrolls += scrolls
            page_record = {
                "url": url,
                "clicks": clicks,
                "scrolls": scrolls,
                "content_chars": content_chars,
                "visited_at": datetime.utcnow().isoformat(),
            }
            if url in self._page_start_times:
                page_record["started_at"] = self._page_start_times[url]
                try:
                    start = datetime.fromisoformat(self._page_start_times[url])
                    end = datetime.utcnow()
                    page_record["duration_seconds"] = (end - start).total_seconds()
                except Exception:
                    pass
            self.page_history.append(page_record)
            self.current_page_url = ""
            self.updated_at = datetime.utcnow().isoformat()
            await self._write()

    async def crawl_complete(self, pages_visited: int, total_clicks: int, total_scrolls: int) -> None:
        async with self._lock:
            self.pages_visited = pages_visited
            self.total_clicks = total_clicks
            self.total_scrolls = total_scrolls
            self.current_page_url = ""
            self.updated_at = datetime.utcnow().isoformat()
            await self._write()

    async def start_extraction(self, total_chunks: int) -> None:
        async with self._lock:
            self.status = "extracting"
            self.phase = "extraction"
            self.total_chunks = total_chunks
            self.current_chunk = 0
            self.chunk_records_so_far = 0
            self.updated_at = datetime.utcnow().isoformat()
            await self._write()

    async def chunk_complete(self, chunk_index: int, records_count: int) -> None:
        async with self._lock:
            self.current_chunk = chunk_index
            self.chunk_records_so_far += records_count
            self.updated_at = datetime.utcnow().isoformat()
            await self._write()

    async def complete(self, total_records: int) -> None:
        async with self._lock:
            self.status = "complete"
            self.phase = "done"
            self.current_page_url = ""
            self.updated_at = datetime.utcnow().isoformat()
            await self._write()

    async def error(self, error_message: str) -> None:
        async with self._lock:
            self.status = "error"
            self.error = error_message
            self.updated_at = datetime.utcnow().isoformat()
            await self._write()

    def get_status(self) -> dict[str, Any]:
        return {
            "source_url": self.source_url,
            "mode": self.mode,
            "status": self.status,
            "phase": self.phase,
            "current_page_url": self.current_page_url,
            "pages_visited": self.pages_visited,
            "total_clicks": self.total_clicks,
            "total_scrolls": self.total_scrolls,
            "current_chunk": self.current_chunk,
            "total_chunks": self.total_chunks,
            "chunk_records_so_far": self.chunk_records_so_far,
            "error": self.error,
            "started_at": self.started_at,
            "updated_at": self.updated_at,
            "page_history": self.page_history,
        }

    async def _write(self) -> None:
        try:
            self.status_file.parent.mkdir(parents=True, exist_ok=True)
            self.status_file.write_text(
                json.dumps(self.get_status(), indent=2, default=str),
                encoding="utf-8",
            )
        except Exception as exc:
            logger.warning("crawl_monitor_write_failed", extra={"error": str(exc)})
