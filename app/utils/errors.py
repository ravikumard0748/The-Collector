class ScraperError(Exception):
    status_code = 500
    code = "scraper_error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class CrawlError(ScraperError):
    status_code = 502
    code = "crawl_failed"


class EmptyPageError(ScraperError):
    status_code = 422
    code = "empty_page"


class NoEntitiesFoundError(ScraperError):
    status_code = 404
    code = "no_entities_found"


class LLMError(ScraperError):
    status_code = 502
    code = "llm_failed"


class OllamaUnavailableError(ScraperError):
    status_code = 503
    code = "ollama_unavailable"
