"""Export helper that persists records to Excel only (no JSON output)."""

from pathlib import Path
from typing import Any

import pandas as pd


def save_results(records: list[dict[str, Any]], base_path: Path) -> dict[str, str]:
    """Save ``records`` to ``<base_path>.xlsx`` only.

    JSON output is intentionally omitted -- the scraper is configured to emit
    Excel exclusively. ``base_path`` should be a path without a suffix; the
    ``.xlsx`` suffix is appended automatically. Parent directories are created
    as needed. Returns a mapping of format name to the written file path (as str).
    """
    base_path = Path(base_path)
    base_path.parent.mkdir(parents=True, exist_ok=True)

    xlsx_path = base_path.with_suffix(".xlsx")
    frame = pd.DataFrame(records) if records else pd.DataFrame()
    frame.to_excel(xlsx_path, index=False)

    return {"xlsx": str(xlsx_path)}
