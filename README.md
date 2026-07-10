# Universal Startup & Incubator Scraper

Backend-only FastAPI service that crawls dynamic websites with Crawl4AI and extracts startup or incubator records using local Llama 3.2 through Ollama.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
crawl4ai-setup
```

Ollama is checked when `/scrape` runs. If it is installed but `llama3.2:latest` is missing, the app runs:

```powershell
ollama pull llama3.2:latest
```

If Ollama is not installed, the app attempts platform-supported installation when `AUTO_INSTALL_OLLAMA=true`; otherwise it returns installation instructions.

## Run

```powershell
uvicorn app.main:app --reload
```

Swagger UI: http://127.0.0.1:8000/docs

## API

```json
POST /scrape
{
  "url": "https://example.com",
  "mode": "startup",
  "export_formats": ["json", "csv", "xlsx"],
  "crawl_detail_pages": true
}
```

`mode` must be `startup` or `incubator`.
