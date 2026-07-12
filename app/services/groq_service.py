import asyncio
import json
import logging
import re
from typing import Any

from groq import Groq

from app.config.settings import settings
from app.utils.errors import LLMError

logger = logging.getLogger(__name__)


def _extract_json(raw: str) -> str:
    stripped = raw.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    match = re.search(r'\{.*\}', stripped, re.DOTALL)
    if match:
        return match.group(0).strip()
    return stripped


class GroqService:
    """Network-based LLM client backed by the Groq API.

    Replaces the previous local Ollama integration. The Groq SDK exposes a
    synchronous client, so all network calls are dispatched onto worker threads
    via ``asyncio.to_thread`` to remain async-compatible.
    """

    def __init__(self) -> None:
        self.api_key = settings.groq_api_key
        self.model = settings.llm_model_name
        self.max_tokens = settings.llm_num_predict
        self.temperature = settings.llm_temperature
        self.chunk_size = settings.llm_chunk_size_chars
        self.reasoning_effort = settings.llm_reasoning_effort
        self._client: Groq | None = None

    def _get_client(self) -> Groq:
        if self._client is None:
            if not self.api_key:
                raise LLMError(
                    "GROQ_API_KEY is not configured. Set it in the .env file or settings."
                )
            self._client = Groq(api_key=self.api_key)
        return self._client

    def _cap_max_tokens(self, prompt: str) -> int:
        """Cap the output tokens so input + output stays under the Groq TPM budget.

        The on_demand tier enforces an 8000 TPM limit. A single request whose
        (estimated input + max_tokens) exceeds that is rejected with 413
        immediately, and retrying cannot help. We therefore shrink max_tokens
        to leave headroom for the input plus a safety margin.
        """
        est_input = len(prompt) // 4
        margin = 300
        cap = settings.llm_max_request_tokens - est_input - margin
        return max(256, min(int(self.max_tokens), cap))

    async def generate_json(self, prompt: str) -> Any:
        client = self._get_client()
        logger.info(
            "llm_prompt",
            extra={"prompt_chars": len(prompt), "prompt_tokens_est": len(prompt) // 4},
        )
        last_error: Exception | None = None
        for attempt in range(4):
            try:
                call_kwargs = {
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": self.temperature,
                    "max_tokens": self._cap_max_tokens(prompt),
                    "response_format": {"type": "json_object"},
                }
                is_reasoning = any(
                    t in self.model.lower()
                    for t in ("gpt-oss", "o1", "o3", "deepseek-r1", "qwq", "reasoning")
                )
                if is_reasoning and self.reasoning_effort:
                    call_kwargs["reasoning_effort"] = self.reasoning_effort
                completion = await asyncio.to_thread(
                    client.chat.completions.create,
                    **call_kwargs,
                )
                raw = completion.choices[0].message.content or ""
                logger.info(
                    "groq_execution",
                    extra={
                        "model": self.model,
                        "usage": str(getattr(completion, "usage", {})),
                        "response_chars": len(raw),
                    },
                )
                try:
                    return json.loads(_extract_json(raw))
                except json.JSONDecodeError as exc:
                    snippet = raw[:500].replace("\n", " ")
                    raise LLMError(
                        f"The LLM did not return valid JSON. Response starts with: {snippet}"
                    ) from exc
            except LLMError:
                raise
            except Exception as exc:
                last_error = exc
                msg = str(exc)
                if "429" in msg or "rate_limit" in msg.lower():
                    # Honour a server-sent Retry-After, otherwise back off
                    # progressively (10s, 20s, 30s, 40s) to ride out free-tier limits.
                    retry_after = 0
                    m = re.search(r"retry-after[:\s]+(\d+)", msg, re.IGNORECASE)
                    if m:
                        retry_after = int(m.group(1))
                    wait = retry_after or (attempt + 1) * 10
                    logger.warning(
                        "groq_rate_limit",
                        extra={"attempt": attempt + 1, "wait_seconds": wait, "error": msg},
                    )
                    await asyncio.sleep(wait)
                    continue
                if "json_validate_failed" in msg or "Failed to validate JSON" in msg:
                    logger.warning(
                        "groq_json_validation_failed",
                        extra={"attempt": attempt + 1, "error": msg},
                    )
                    await asyncio.sleep(5)
                    continue
                raise LLMError(f"Groq generation failed: {exc}") from exc
        raise LLMError(f"Groq generation failed after retries: {last_error}") from last_error

    async def batch_generate(self, prompts: list[str]) -> list[Any]:
        """Generate responses for multiple prompts in parallel.

        Exceptions are returned in-place (via ``return_exceptions=True``) so a
        single failed chunk does not abort the entire batch.
        """
        tasks = [self.generate_json(prompt) for prompt in prompts]
        return await asyncio.gather(*tasks, return_exceptions=True)
