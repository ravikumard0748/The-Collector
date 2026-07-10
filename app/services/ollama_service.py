import asyncio
import json
import logging
import platform
import re
import shutil
import subprocess
import time
from typing import Any

import httpx

from app.config.settings import settings
from app.utils.errors import LLMError, OllamaUnavailableError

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


class OllamaService:
    def __init__(self) -> None:
        self.host = str(settings.ollama_host).rstrip("/")
        self.model = settings.llm_model_name
        self._ready = False

    async def ensure_ready(self) -> None:
        if self._ready:
            return
        if not shutil.which("ollama"):
            await self._install_or_raise()
        await self._ensure_server_available()
        if not await self._model_exists():
            await self._pull_model_once()
        self._ready = True

    async def generate_json(self, prompt: str) -> Any:
        await self.ensure_ready()
        start = time.perf_counter()
        raw = ""
        last_error: Exception | None = None
        attempts = settings.llm_retry_count + 1
        for attempt in range(1, attempts + 1):
            try:
                raw = await self._do_generate(prompt)
                break
            except LLMError as exc:
                last_error = exc
                if attempt < attempts:
                    logger.warning(
                        "llm_retry", extra={"attempt": attempt, "error": str(exc)}
                    )
                    await asyncio.sleep(attempt * 2)
                    continue
                raise LLMError(
                    f"Ollama generation failed after {attempt} attempt(s): {last_error}"
                ) from last_error

        logger.info(
            "llm_execution",
            extra={
                "model": self.model,
                "time_taken_seconds": round(time.perf_counter() - start, 3),
                "response_chars": len(raw),
            },
        )
        try:
            return json.loads(_extract_json(raw))
        except json.JSONDecodeError as exc:
            snippet = raw[:500].replace("\n", " ")
            raise LLMError(f"The LLM did not return valid JSON. Response starts with: {snippet}") from exc

    async def _do_generate(self, prompt: str) -> str:
        logger.info(
            "llm_prompt", extra={"prompt_chars": len(prompt), "prompt_tokens_est": len(prompt) // 4}
        )
        timeout = httpx.Timeout(
            connect=10.0,
            read=float(settings.llm_timeout_seconds),
            write=30.0,
            pool=10.0,
        )
        raw = ""
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{self.host}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": True,
                    "format": "json",
                    "options": {
                        "temperature": 0,
                        "num_ctx": settings.llm_num_ctx,
                        "num_predict": settings.llm_num_predict,
                    },
                },
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if "response" in event:
                        raw += event["response"]
                    if event.get("done"):
                        break
        logger.info("llm_raw_response", extra={"raw_chars": len(raw), "raw_preview": raw[:200]})
        return raw
    async def _ensure_server_available(self) -> None:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(f"{self.host}/api/tags")
                response.raise_for_status()
                return
        except httpx.HTTPError:
            process = await asyncio.create_subprocess_exec(
                "ollama",
                "serve",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.sleep(3)
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    response = await client.get(f"{self.host}/api/tags")
                    response.raise_for_status()
                    return
            except httpx.HTTPError as exc:
                process.terminate()
                raise OllamaUnavailableError(
                    "Ollama is installed but not reachable. Start it with `ollama serve`."
                ) from exc

    async def _model_exists(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(f"{self.host}/api/tags")
                response.raise_for_status()
                models = response.json().get("models", [])
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(f"Unable to query Ollama models: {exc}") from exc
        names = {model.get("name") for model in models}
        return self.model in names

    async def _pull_model_once(self) -> None:
        logger.info("ollama_model_pull_start", extra={"model": self.model})
        process = await asyncio.create_subprocess_exec(
            "ollama",
            "pull",
            self.model,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            raise OllamaUnavailableError(
                f"Failed to pull {self.model}: {(stderr or stdout).decode(errors='ignore')}"
            )
        logger.info("ollama_model_pull_complete", extra={"model": self.model})

    async def _install_or_raise(self) -> None:
        if not settings.auto_install_ollama:
            raise OllamaUnavailableError(self._install_instructions())

        system = platform.system().lower()
        command: list[str] | None = None
        if system == "windows" and shutil.which("winget"):
            command = ["winget", "install", "--id", "Ollama.Ollama", "-e", "--silent"]
        elif system == "darwin" and shutil.which("brew"):
            command = ["brew", "install", "ollama"]

        if not command:
            raise OllamaUnavailableError(self._install_instructions())

        completed = await asyncio.to_thread(
            subprocess.run,
            command,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0 or not shutil.which("ollama"):
            raise OllamaUnavailableError(
                f"Automatic Ollama install failed. {self._install_instructions()}"
            )

    def _install_instructions(self) -> str:
        system = platform.system().lower()
        if system == "windows":
            return "Install Ollama from https://ollama.com/download/windows or run `winget install --id Ollama.Ollama -e`."
        if system == "darwin":
            return "Install Ollama from https://ollama.com/download/mac or run `brew install ollama`."
        return "Install Ollama from https://ollama.com/download/linux, then run `ollama serve`."


