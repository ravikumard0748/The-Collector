import json
import logging
from typing import Any

from pydantic import ValidationError

from app.config.settings import settings
from app.models.crawl import CrawlResult
from app.schemas.scrape import IncubatorRecord, ScrapeMode, StartupRecord
from app.services.ollama_service import OllamaService
from app.utils.errors import LLMError, NoEntitiesFoundError

logger = logging.getLogger(__name__)


class EntityExtractor:
    def __init__(self, ollama: OllamaService | None = None) -> None:
        self.ollama = ollama or OllamaService()

    async def extract(self, crawl_result: CrawlResult, mode: ScrapeMode) -> list[dict[str, Any]]:
        content = self._build_content(crawl_result, mode)
        if not content.strip():
            raise NoEntitiesFoundError("No textual content was available for extraction.")

        prompt = self._build_prompt(content, mode)
        logger.info(
            "llm_prompt_built",
            extra={
                "mode": mode.value,
                "content_chars": len(content),
                "prompt_chars": len(prompt),
                "context_limit": settings.llm_context_char_limit,
            },
        )
        payload = await self.ollama.generate_json(prompt)
        logger.info("llm_raw_response", extra={"response": str(payload)[:500]})
        records = self._coerce_records(payload)
        validated = self._validate_records(records, mode)
        deduped = self._deduplicate(validated, mode)

        logger.info("records_extracted", extra={"mode": mode.value, "records_extracted": len(deduped)})
        if not deduped:
            raise NoEntitiesFoundError(f"No {mode.value} entities were found in the crawled content.")
        return deduped

    def _build_content(self, crawl_result: CrawlResult, mode: ScrapeMode) -> str:
        pages = crawl_result.pages
        if not pages:
            return ""

        per_page = settings.llm_content_token_budget // len(pages)
        page_blocks: list[str] = []

        for page in pages:
            body = page.markdown or page.text or page.html
            if not body:
                continue

            relevant_lines = self._sample_lines(body, per_page)
            selected = "\n".join(relevant_lines).strip()

            page_blocks.append(f"Source URL: {page.url}\n\n{selected}")

        content = "\n\n--- PAGE BREAK ---\n\n".join(page_blocks)
        return content

    def _normalize_line(self, line: str) -> str:
        return " ".join(line.split())

    def _sample_lines(self, body: str, max_chars: int) -> list[str]:
        keywords = self._keywords_for_mode()
        return self._keyword_guided_sample(body, max_chars, keywords)

    def _keyword_guided_sample(self, body: str, max_chars: int, keywords: tuple[str, ...]) -> list[str]:
        lines = [line.strip() for line in body.splitlines() if line.strip()]
        if not lines:
            return []

        keyword_indices: list[int] = []
        lowered_keywords = [k.lower() for k in keywords]
        for idx, line in enumerate(lines):
            lowered = line.lower()
            if any(keyword in lowered for keyword in lowered_keywords):
                keyword_indices.append(idx)

        if not keyword_indices:
            return self._uniform_sample(lines, max_chars)

        selected_indices: set[int] = set()
        window_before = 3
        window_after = 8
        for idx in keyword_indices:
            start = max(0, idx - window_before)
            end = min(len(lines), idx + window_after + 1)
            selected_indices.update(range(start, end))

        ordered_indices = sorted(selected_indices)
        sampled: list[str] = []
        total = 0
        seen: set[str] = set()
        for idx in ordered_indices:
            normalized = self._normalize_line(lines[idx])
            if not normalized or normalized in seen:
                continue
            if total + len(normalized) > max_chars:
                break
            sampled.append(normalized)
            seen.add(normalized)
            total += len(normalized)
        return sampled

    def _uniform_sample(self, lines: list[str], max_chars: int) -> list[str]:
        sampled: list[str] = []
        total = 0
        seen: set[str] = set()
        for line in lines:
            normalized = self._normalize_line(line)
            if not normalized or normalized in seen:
                continue
            if total + len(normalized) > max_chars:
                break
            sampled.append(normalized)
            seen.add(normalized)
            total += len(normalized)
        return sampled

    def _keywords_for_mode(self) -> tuple[str, ...]:
        return (
            "incubator", "incubation", "accelerator", "startup", "company",
            "mentor", "host institute", "sector", "industry", "city", "state",
            "website", "description", "about", "name", "profile", "contact",
        )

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
