"""Simple export helpers that persist records to JSON and Excel side by side."""

import json
from pathlib import Path
from typing import Any

import pandas as pd


def save_results(records: list[dict[str, Any]], base_path: Path) -> dict[str, str]:
    """Save ``records`` to both ``<base_path>.json`` and ``<base_path>.xlsx``.

    ``base_path`` should be a path without a suffix; the ``.json`` and ``.xlsx``
    suffixes are appended automatically. Parent directories are created as
    needed. Returns a mapping of format name to the written file path (as str).
    """
    base_path = Path(base_path)
    base_path.parent.mkdir(parents=True, exist_ok=True)

    json_path = base_path.with_suffix(".json")
    json_path.write_text(
        json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    xlsx_path = base_path.with_suffix(".xlsx")
    frame = pd.DataFrame(records) if records else pd.DataFrame()
    frame.to_excel(xlsx_path, index=False)

    return {"json": str(json_path), "xlsx": str(xlsx_path)}
