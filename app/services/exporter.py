import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from app.config.settings import settings
from app.schemas.scrape import ExportFormat, ScrapeMode


class Exporter:
    def export(self, records: list[dict[str, Any]], mode: ScrapeMode, formats: list[ExportFormat]) -> dict[str, Path]:
        if not formats:
            return {}
        settings.export_directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
        base = settings.export_directory / f"{mode.value}_scrape_{stamp}"
        exports: dict[str, Path] = {}

        for export_format in formats:
            if export_format == ExportFormat.json:
                path = base.with_suffix(".json")
                path.write_text(json.dumps(records, indent=2), encoding="utf-8")
            elif export_format == ExportFormat.csv:
                path = base.with_suffix(".csv")
                pd.DataFrame(records).to_csv(path, index=False)
            elif export_format == ExportFormat.xlsx:
                path = base.with_suffix(".xlsx")
                pd.DataFrame(records).to_excel(path, index=False)
            else:
                continue
            exports[export_format.value] = path
        return exports
