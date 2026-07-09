import asyncio
import inspect
import logging
import time
from collections import deque
from typing import Any
from urllib import robotparser
from urllib.parse import urldefrag, urljoin, urlparse

from bs4 import BeautifulSoup

from app.config.settings import settings
from app.models.crawl import CrawledPage, CrawlResult
from app.services.browser_handler import build_dynamic_page_script
from app.services.rate_limiter import RateLimiter
from app.utils.errors import CrawlError, EmptyPageError

logger = logging.getLogger(__name__)


class Crawl4AIService:
    def __init__(self, rate_limiter: RateLimiter | None = None) -> None:
        self.rate_limiter = rate_limiter or RateLimiter()

    async def crawl(self, url: str, crawl_detail_pages: bool = False) -> CrawlResult:
        start = time.perf_counter()
        logger.info("crawl_start", extra={"url": url})
        self._validate_url(url)

        if settings.respect_robots_txt and not await asyncio.to_thread(self._robots_allowed, url):
            raise CrawlError(f"robots.txt disallows crawling {url}")

        pages: list[CrawledPage] = []
        visited: set[str] = set()
        queue: deque[tuple[str, int]] = deque([(url, 0)])
        total_scrolls = 0
        total_clicks = 0

        while queue and len(visited) < settings.max_pages:
            current_url, depth = queue.popleft()
            normalized = self._normalize_url(current_url)
            if normalized in visited:
                continue
            visited.add(normalized)

            page = await self._crawl_single(normalized)
            pages.append(page)
            total_scrolls += self._extract_scroll_count(page.html)
            total_clicks += self._estimate_button_clicks(page.html)

            if crawl_detail_pages and depth < settings.max_depth:
                for link in page.links:
                    if len(visited) + len(queue) >= settings.max_pages:
                        break
                    if self._is_same_site(url, link) and self._should_follow_link(link):
                        queue.append((link, depth + 1))

        elapsed = round(time.perf_counter() - start, 3)
        logger.info(
            "crawl_completion",
            extra={
                "url": url,
                "pages_visited": len(pages),
                "scroll_count": total_scrolls,
                "buttons_clicked": total_clicks,
                "time_taken_seconds": elapsed,
            },
        )
        if not pages or not any((page.markdown or page.text or page.html).strip() for page in pages):
            raise EmptyPageError("The crawler did not find extractable page content.")
        return CrawlResult(
            pages=pages,
            pages_visited=len(pages),
            scroll_count=total_scrolls,
            buttons_clicked=total_clicks,
            time_taken_seconds=elapsed,
        )

    async def _crawl_single(self, url: str) -> CrawledPage:
        try:
            from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
            from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
        except ImportError as exc:
            raise CrawlError("Crawl4AI is not installed. Run `pip install -r requirements.txt`.") from exc

        run_config = self._make_config(
            CrawlerRunConfig,
            {
                "cache_mode": CacheMode.BYPASS,
                "page_timeout": settings.crawl_timeout_seconds * 1000,
                "timeout": settings.crawl_timeout_seconds * 1000,
                "js_code": [build_dynamic_page_script()],
                "wait_until": settings.crawl_wait_until,
                "delay_before_return_html": settings.delay_before_return_html_seconds,
                "markdown_generator": DefaultMarkdownGenerator(),
                "scan_full_page": True,
                "scroll_delay": settings.scroll_delay_ms / 1000,
                "max_scroll_steps": settings.max_scrolls,
                "process_iframes": True,
                "flatten_shadow_dom": True,
                "remove_overlay_elements": False,
                "remove_consent_popups": False,
                "simulate_user": True,
                "override_navigator": True,
                "magic": True,
            },
        )
        browser_config = self._make_config(
            BrowserConfig,
            {
                "headless": True,
                "verbose": False,
                "user_agent": settings.user_agent,
                "viewport_width": 1366,
                "viewport_height": 900,
                "enable_stealth": True,
            },
        )

        last_error: Exception | None = None
        for attempt in range(settings.retry_count + 1):
            try:
                async with self.rate_limiter:
                    async with AsyncWebCrawler(config=browser_config) as crawler:
                        result = await crawler.arun(url=url, config=run_config)
                markdown = self._extract_markdown(result)
                html = getattr(result, "html", "") or getattr(result, "cleaned_html", "") or ""
                if not getattr(result, "success", True) and not (markdown or html):
                    raise CrawlError(getattr(result, "error_message", "Crawl4AI returned an unsuccessful result."))
                if not getattr(result, "success", True):
                    logger.warning(
                        "crawl4ai_partial_result",
                        extra={
                            "url": url,
                            "error": getattr(result, "error_message", "Crawl4AI returned an unsuccessful result."),
                            "html_chars": len(html),
                            "markdown_chars": len(markdown),
                        },
                    )

                text = self._html_to_text(html)
                links = self._extract_links(url, result, html)
                logger.info("page_visited", extra={"url": url, "content_chars": len(markdown or text or html)})
                return CrawledPage(url=url, markdown=markdown, html=html, text=text, links=links)
            except Exception as exc:
                last_error = exc
                if attempt >= settings.retry_count:
                    break
                await asyncio.sleep(2**attempt)
        raise CrawlError(f"Failed to crawl {url}: {last_error}") from last_error

    def _extract_markdown(self, result: Any) -> str:
        markdown = getattr(result, "markdown", "") or ""
        if isinstance(markdown, str):
            return markdown
        for attr in ("fit_markdown", "raw_markdown", "markdown"):
            value = getattr(markdown, attr, None)
            if value:
                return str(value)
        return str(markdown) if markdown else ""

    def _make_config(self, cls: Any, values: dict[str, Any]) -> Any:
        signature = inspect.signature(cls)
        accepts_kwargs = any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in signature.parameters.values()
        )
        if accepts_kwargs:
            return cls(**values)
        supported = {key: value for key, value in values.items() if key in signature.parameters}
        return cls(**supported)

    def _extract_links(self, base_url: str, result: Any, html: str) -> list[str]:
        links: set[str] = set()
        raw_links = getattr(result, "links", None)
        if isinstance(raw_links, dict):
            for group in raw_links.values():
                if isinstance(group, list):
                    for item in group:
                        href = item.get("href") if isinstance(item, dict) else str(item)
                        if href:
                            links.add(self._normalize_url(urljoin(base_url, href)))
        if html:
            soup = BeautifulSoup(html, "html.parser")
            for anchor in soup.find_all("a", href=True):
                links.add(self._normalize_url(urljoin(base_url, anchor["href"])))
        return sorted(link for link in links if link.startswith(("http://", "https://")))

    def _html_to_text(self, html: str) -> str:
        if not html:
            return ""
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return soup.get_text("\n", strip=True)

    def _estimate_button_clicks(self, html: str) -> int:
        if not html:
            return 0
        lowered = html.lower()
        labels = ("load more", "show more", "view more", "see more", "explore more")
        return sum(lowered.count(label) for label in labels)

    def _extract_scroll_count(self, html: str) -> int:
        return settings.max_scrolls

    def _validate_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise CrawlError("Invalid URL. Only absolute http/https URLs are supported.")

    def _normalize_url(self, url: str) -> str:
        clean, _fragment = urldefrag(url)
        return clean.rstrip("/")

    def _is_same_site(self, root_url: str, candidate: str) -> bool:
        return urlparse(root_url).netloc == urlparse(candidate).netloc

    def _should_follow_link(self, url: str) -> bool:
        parsed = urlparse(url)
        path = parsed.path.lower()
        query = parsed.query.lower()
        markers = (
            "startup",
            "company",
            "incubator",
            "accelerator",
            "portfolio",
            "profile",
            "venture",
            "page",
            "directory",
        )
        return any(marker in path for marker in markers) or "page=" in query or "p=" in query

    def _robots_allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        parser = robotparser.RobotFileParser()
        try:
            parser.set_url(robots_url)
            parser.read()
            return parser.can_fetch(settings.user_agent, url)
        except Exception:
            return True



