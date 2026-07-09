from fastapi import FastAPI

from app.api.routes import router
from app.config.settings import settings
from app.utils.logging import configure_logging


configure_logging()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Generic startup/incubator scraper powered by Crawl4AI and local Ollama.",
)

app.include_router(router)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
