import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from app.schemas.scrape import CrawlStats, ScrapeRequest, ScrapeResponse
from app.services.crawler import Crawl4AIService
from app.services.crawl_monitor import CrawlMonitor
from app.services.exporter import Exporter
from app.services.extractor import EntityExtractor
from app.utils.errors import ScraperError

router = APIRouter(tags=["scraper"])
logger = logging.getLogger(__name__)

_current_monitor: CrawlMonitor | None = None


def _set_monitor(monitor: CrawlMonitor) -> None:
    global _current_monitor
    _current_monitor = monitor


def _get_monitor() -> CrawlMonitor:
    global _current_monitor
    if _current_monitor is None:
        _current_monitor = CrawlMonitor()
    return _current_monitor


@router.get("/monitor")
async def monitor_status() -> dict[str, Any]:
    monitor = _get_monitor()
    return monitor.get_status()


@router.post("/scrape", response_model=ScrapeResponse)
async def scrape(request: ScrapeRequest) -> ScrapeResponse:
    monitor = CrawlMonitor()
    _set_monitor(monitor)
    crawler = Crawl4AIService(monitor=monitor)
    extractor = EntityExtractor(monitor=monitor)
    exporter = Exporter()

    try:
        crawl_result = await crawler.crawl(str(request.url), crawl_detail_pages=request.crawl_detail_pages)
        await monitor.start_extraction(0)
        records = await extractor.extract(crawl_result, request.mode)
        exports = exporter.export(records, request.mode, request.export_formats)
        chunk_exports = extractor.chunk_exports
        await monitor.complete(len(records))
        logger.info(
            "scrape_completed",
            extra={
                "mode": request.mode.value,
                "records": len(records),
                "chunk_count": len(chunk_exports),
            },
        )
        return ScrapeResponse(
            mode=request.mode,
            source_url=str(request.url),
            count=len(records),
            records=records,
            crawl_stats=CrawlStats(
                pages_visited=crawl_result.pages_visited,
                scroll_count=crawl_result.scroll_count,
                buttons_clicked=crawl_result.buttons_clicked,
                time_taken_seconds=crawl_result.time_taken_seconds,
            ),
            exports=exports,
            chunk_exports=chunk_exports,
        )
    except ScraperError as exc:
        await monitor.error(f"{exc.code}: {exc.message}")
        logger.error("scrape_failed", extra={"error_code": exc.code, "error_message": exc.message})
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc

