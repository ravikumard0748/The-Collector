import logging

from fastapi import APIRouter, HTTPException

from app.schemas.scrape import CrawlStats, ScrapeRequest, ScrapeResponse
from app.services.crawler import Crawl4AIService
from app.services.exporter import Exporter
from app.services.extractor import EntityExtractor
from app.utils.errors import ScraperError

router = APIRouter(tags=["scraper"])
logger = logging.getLogger(__name__)


@router.post("/scrape", response_model=ScrapeResponse)
async def scrape(request: ScrapeRequest) -> ScrapeResponse:
    crawler = Crawl4AIService()
    extractor = EntityExtractor()
    exporter = Exporter()

    try:
        crawl_result = await crawler.crawl(str(request.url), crawl_detail_pages=request.crawl_detail_pages)
        records = await extractor.extract(crawl_result, request.mode)
        exports = exporter.export(records, request.mode, request.export_formats)
        # Each chunk's output was saved separately (JSON + Excel) during extraction.
        chunk_exports = extractor.chunk_exports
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
        logger.error("scrape_failed", extra={"error_code": exc.code, "error_message": exc.message})
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc

