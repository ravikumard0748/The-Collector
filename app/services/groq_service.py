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
    """Network-based LLM client backed by the Groq API with multi-level
    fallback: models first, then API keys.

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
        self.fallback_models: list[str] = list(settings.llm_fallback_models)
        self.fallback_api_keys: list[str] = list(settings.groq_fallback_api_keys)

    def _get_client(self, api_key: str) -> Groq:
        if not api_key:
            raise LLMError("Empty Groq API key.")
        return Groq(api_key=api_key)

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

    def _build_retry_sequence(self) -> list[tuple[str, str]]:
        """Build ordered (model, api_key) pairs to try.

        Order:
        1. Primary key + primary model
        2. Primary key + each fallback model
        3. Each fallback key + primary model
        4. Each fallback key + each fallback model
        """
        sequence: list[tuple[str, str]] = [(self.model, self.api_key)]
        for model in self.fallback_models:
            if model != self.model:
                sequence.append((model, self.api_key))
        for key in self.fallback_api_keys:
            sequence.append((self.model, key))
            for model in self.fallback_models:
                if model != self.model:
                    sequence.append((model, key))
        return sequence

    async def _call_once(self, client: Groq, model: str, prompt: str) -> Any:
        """Single attempt with a specific client/model pair (no retries)."""
        call_kwargs = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperature,
            "max_tokens": self._cap_max_tokens(prompt),
            "response_format": {"type": "json_object"},
        }
        is_reasoning = any(
            t in model.lower()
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
                "model": model,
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

    async def _try_with_retries(self, client: Groq, model: str, prompt: str) -> Any:
        """Try a single (model, api_key) pair up to 4 times with backoff."""
        last_error: Exception | None = None
        for attempt in range(4):
            try:
                return await self._call_once(client, model, prompt)
            except LLMError:
                raise
            except Exception as exc:
                last_error = exc
                msg = str(exc)
                if "429" in msg or "rate_limit" in msg.lower():
                    retry_after = 0
                    m = re.search(r"retry-after[:\s]+(\d+)", msg, re.IGNORECASE)
                    if m:
                        retry_after = int(m.group(1))
                    wait = retry_after or (attempt + 1) * 10
                    logger.warning(
                        "groq_rate_limit",
                        extra={
                            "attempt": attempt + 1,
                            "model": model,
                            "wait_seconds": wait,
                            "error": msg,
                        },
                    )
                    await asyncio.sleep(wait)
                    continue
                if "json_validate_failed" in msg or "Failed to validate JSON" in msg:
                    logger.warning(
                        "groq_json_validation_failed",
                        extra={"attempt": attempt + 1, "model": model, "error": msg},
                    )
                    await asyncio.sleep(5)
                    continue
                raise LLMError(f"Groq generation failed with {model}: {exc}") from exc
        raise LLMError(
            f"Groq generation failed after retries with {model}: {last_error}"
        ) from last_error

    async def generate_json(self, prompt: str) -> Any:
        sequence = self._build_retry_sequence()
        logger.info(
            "llm_prompt",
            extra={"prompt_chars": len(prompt), "prompt_tokens_est": len(prompt) // 4},
        )
        logger.info(
            "groq_retry_sequence_start",
            extra={"total_combinations": len(sequence)},
        )
        last_error: Exception | None = None
        for i, (model, api_key) in enumerate(sequence):
            masked_key = api_key[:7] + "****" + api_key[-4:] if len(api_key) > 11 else "****"
            logger.info(
                "groq_attempt",
                extra={
                    "attempt": i + 1,
                    "model": model,
                    "api_key_masked": masked_key,
                },
            )
            try:
                client = self._get_client(api_key)
                result = await self._try_with_retries(client, model, prompt)
                logger.info(
                    "groq_attempt_success",
                    extra={"attempt": i + 1, "model": model},
                )
                return result
            except LLMError as exc:
                last_error = exc
                logger.warning(
                    "groq_attempt_failed",
                    extra={
                        "attempt": i + 1,
                        "model": model,
                        "api_key_masked": masked_key,
                        "error": str(exc),
                    },
                )
                continue
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "groq_attempt_failed",
                    extra={
                        "attempt": i + 1,
                        "model": model,
                        "api_key_masked": masked_key,
                        "error": str(exc),
                    },
                )
                continue
        raise LLMError(
            f"All {len(sequence)} model/key combinations exhausted. Last error: {last_error}"
        ) from last_error

    async def batch_generate(self, prompts: list[str]) -> list[Any]:
        """Generate responses for multiple prompts in parallel.

        Exceptions are returned in-place (via ``return_exceptions=True``) so a
        single failed chunk does not abort the entire batch.
        """
        tasks = [self.generate_json(prompt) for prompt in prompts]
        return await asyncio.gather(*tasks, return_exceptions=True)
