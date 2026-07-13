import asyncio
import json
import logging
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from app.config.settings import settings
from app.models.crawl import CrawlResult
from app.schemas.scrape import IncubatorRecord, ScrapeMode, StartupRecord
from app.services.groq_service import GroqService
from app.utils.errors import LLMError, NoEntitiesFoundError
from app.utils.export_utils import save_results
from app.services.crawl_monitor import CrawlMonitor

logger = logging.getLogger(__name__)


class EntityExtractor:
    def __init__(self, groq: GroqService | None = None, monitor: CrawlMonitor | None = None) -> None:
        self.groq = groq or GroqService()
        self.monitor = monitor
        # Populated after each extract() call for downstream export/reporting.
        self.chunk_results: list[list[dict[str, Any]]] = []
        self.chunk_exports: list[dict[str, Any]] = []

    async def extract(self, crawl_result: CrawlResult, mode: ScrapeMode) -> list[dict[str, Any]]:
        self.chunk_results = []
        self.chunk_exports = []

        content = self._build_content(crawl_result, mode)
        if not content.strip():
            if self.monitor:
                await self.monitor.error("No textual content was available for extraction.")
            raise NoEntitiesFoundError("No textual content was available for extraction.")

        chunks = self._chunk_content(content)
        prompts = [self._build_prompt(chunk, mode) for chunk in chunks]
        logger.info(
            "extraction_start",
            extra={
                "mode": mode.value,
                "total_chunks": len(chunks),
                "content_chars": len(content),
            },
        )
        if self.monitor:
            await self.monitor.start_extraction(len(chunks))
        logger.info(
            "llm_chunks_built",
            extra={
                "mode": mode.value,
                "content_chars": len(content),
                "chunk_count": len(chunks),
                "chunk_sizes": [len(c) for c in chunks],
                "chunk_size_limit": settings.llm_chunk_size_chars,
            },
        )

        stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        merged: list[dict[str, Any]] = []
        errors: list[str] = []
        incremental_base = settings.export_directory / f"{mode.value}_scrape_incremental_{stamp}"

        for index, prompt in enumerate(prompts, start=1):
            try:
                payload = await self.groq.generate_json(prompt)
            except Exception as exc:
                errors.append(f"chunk {index}: {exc}")
                logger.warning(
                    "llm_chunk_failed", extra={"chunk": index, "error": str(exc)}
                )
                if index < len(prompts):
                    await asyncio.sleep(settings.llm_inter_chunk_delay_seconds)
                continue
            try:
                records = self._coerce_records(payload)
                validated = self._validate_records(records, mode)
                deduped = self._deduplicate(validated, mode)
            except LLMError as exc:
                errors.append(f"chunk {index}: {exc}")
                logger.warning(
                    "llm_chunk_invalid", extra={"chunk": index, "error": str(exc)}
                )
                if index < len(prompts):
                    await asyncio.sleep(settings.llm_inter_chunk_delay_seconds)
                continue

            base = settings.export_directory / f"{mode.value}_chunk_{index}_{stamp}"
            files = save_results(deduped, base)
            self.chunk_results.append(deduped)
            self.chunk_exports.append(
                {"chunk": index, "count": len(deduped), "exports": files}
            )
            merged.extend(deduped)
            save_results(merged, incremental_base)
            if self.monitor:
                await self.monitor.chunk_complete(index, len(deduped))
            logger.info(
                "extraction_chunk_complete",
                extra={
                    "chunk": index,
                    "total_chunks": len(chunks),
                    "records_in_chunk": len(deduped),
                    "total_records_so_far": len(merged),
                    "incremental_saved": True,
                },
            )

            if index < len(prompts):
                await asyncio.sleep(settings.llm_inter_chunk_delay_seconds)

        # Final merge across all chunk outputs.
        final = self._deduplicate(merged, mode)
        logger.info(
            "records_extracted",
            extra={
                "mode": mode.value,
                "records_extracted": len(final),
                "chunk_count": len(chunks),
            },
        )
        if not final:
            if errors:
                raise LLMError(
                    "All chunks failed to produce records: " + "; ".join(errors)
                )
            raise NoEntitiesFoundError(
                f"No {mode.value} entities were found in the crawled content."
            )
        logger.info(
            "extraction_complete",
            extra={
                "mode": mode.value,
                "total_records": len(final),
                "total_chunks": len(chunks),
                "errors": errors,
            },
        )
        if self.monitor:
            await self.monitor.complete(len(final))
        return final

    def _chunk_content(self, content: str) -> list[str]:
        """Split content into chunks that stay within the token/char budget.

        Prefers to split on page-break boundaries so pages stay intact, and
        falls back to hard character slicing for any single oversized page.
        """
        limit = settings.llm_chunk_size_chars
        if len(content) <= limit:
            return [content]

        separator = "\n\n--- PAGE BREAK ---\n\n"
        pages = content.split(separator)
        chunks: list[str] = []
        current = ""

        for page in pages:
            # A single page larger than the limit must be hard-split.
            if len(page) > limit:
                if current:
                    chunks.append(current)
                    current = ""
                for start in range(0, len(page), limit):
                    chunks.append(page[start : start + limit])
                continue

            candidate = page if not current else current + separator + page
            if len(candidate) > limit:
                chunks.append(current)
                current = page
            else:
                current = candidate

        if current:
            chunks.append(current)

        # Merge small trailing fragments back into the previous chunk to avoid
        # unnecessary Groq calls for tiny edge-content chunks.
        if len(chunks) > 1:
            last = chunks[-1]
            if len(last) < limit * 0.2:
                chunks[-2] = chunks[-2] + separator + last
                chunks.pop()

        return chunks

    def _strip_links(self, body: str) -> str:
        """Remove hyperlinks from content to reduce token count."""
        import re
        try:
            from bs4 import BeautifulSoup
            if "<a " in body.lower() or "<a>" in body.lower():
                soup = BeautifulSoup(body, "html.parser")
                for tag in soup.find_all("a"):
                    tag.decompose()
                return soup.get_text("\n", strip=True)
        except ImportError:
            pass
        body = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', body)
        body = re.sub(r'https?://\S+', '', body)
        return body

    def _build_content(self, crawl_result: CrawlResult, mode: ScrapeMode) -> str:
        pages = crawl_result.pages
        if not pages:
            return ""

        page_blocks: list[str] = []

        for page in pages:
            body = page.text or page.html or page.markdown
            if not body:
                continue

            stripped = self._strip_links(body)
            page_blocks.append(f"Source URL: {page.url}\n\n{stripped}")

        content = "\n\n--- PAGE BREAK ---\n\n".join(page_blocks)
        return content

    def _build_prompt(self, content: str, mode: ScrapeMode) -> str:
        if mode == ScrapeMode.startup:
            entity = "startup"
            required = "startup_name"
            schema = {
                "records": [
                    {
                        "startup_name": "string",
                        "city": "string or null",
                        "state": "string or null",
                        "website": "string or null",
                        "industry": "string or null",
                        "description": "string or null",
                        "source_url": "string or null",
                    }
                ]
            }
        else:
            entity = "incubator"
            required = "incubator_name"
            schema = {
                "records": [
                    {
                        "incubator_name": "string",
                        "city": "string or null",
                        "state": "string or null",
                        "website": "string or null",
                        "description": "string or null",
                        "source_url": "string or null",
                    }
                ]
            }

        return f"""
You are a factual information extraction engine.

Task:
Extract every distinct {entity} entity from the provided crawled website content. Output one JSON record per entity.

Rules:
- Return valid JSON only. No markdown, prose, comments, or trailing text.
- Use exactly this top-level shape: {json.dumps(schema)}
- The field `{required}` is mandatory for every record.
- Each row, card, or entry on the page is a separate entity. Do NOT merge records across different entities.
- Extract only facts explicitly present in the content. Never invent, infer, or hallucinate missing values.
- Preserve original names exactly as written.
- Optional unavailable fields must be null or omitted.
- Identify city, state, and website when explicitly present in the content.
- Use source_url from the matching page section whenever possible.
- The number of records in the output must match the number of distinct {entity} entities visible in the content.

Content:
{content}
""".strip()

    def _coerce_records(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, dict):
            records = payload.get("records", payload.get("data", payload.get("items", [])))
        else:
            records = payload
        if not isinstance(records, list):
            raise LLMError("The LLM JSON did not contain a records array.")
        return [record for record in records if isinstance(record, dict)]

    def _validate_records(self, records: list[dict[str, Any]], mode: ScrapeMode) -> list[dict[str, Any]]:
        model = StartupRecord if mode == ScrapeMode.startup else IncubatorRecord
        valid: list[dict[str, Any]] = []
        for record in records:
            try:
                cleaned = {key: value for key, value in record.items() if value not in ("", [], {})}
                valid.append(model.model_validate(cleaned).model_dump(exclude_none=True))
            except ValidationError:
                continue
        return valid

    def _deduplicate(self, records: list[dict[str, Any]], mode: ScrapeMode) -> list[dict[str, Any]]:
        name_key = "startup_name" if mode == ScrapeMode.startup else "incubator_name"
        seen: set[tuple[str, str]] = set()
        deduped: list[dict[str, Any]] = []
        for record in records:
            name = str(record.get(name_key, "")).strip().lower()
            url = str(record.get("website") or record.get("source_url") or "").strip().lower()
            key = (name, url)
            if not name or key in seen:
                continue
            seen.add(key)
            deduped.append(record)
        return deduped
