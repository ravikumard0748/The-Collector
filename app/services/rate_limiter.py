import asyncio
import random

from app.config.settings import settings


class RateLimiter:
    def __init__(self) -> None:
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_requests)

    async def __aenter__(self) -> "RateLimiter":
        await self._semaphore.acquire()
        delay = random.uniform(
            settings.rate_limit_min_delay_seconds,
            settings.rate_limit_max_delay_seconds,
        )
        if delay > 0:
            await asyncio.sleep(delay)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self._semaphore.release()
