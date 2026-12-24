"""Write the investigation that anyone can read at /example, without an account.

    python scripts/build_example.py

The shop is made up and the day is fixed. The engine is the real one: every query in the
file was run, and no AI is involved, so the page says the same thing every time.
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import run_local  # noqa: E402  sets the environment so no cloud service is touched

# isort: split

from measure_accuracy import TODAY  # noqa: E402

from app.services import planted, sample_data  # noqa: E402

PAGE = run_local.BACKEND.parent / "frontend" / "lib" / "example-investigation.json"


async def build() -> dict[str, object]:
    result = await planted.investigate(TODAY, sample_data.PLANTED, seed=20)
    return {
        "title": result["story"]["headline"],
        "dataset_name": sample_data.NAME,
        "result": result,
        "completed_at": datetime(TODAY.year, TODAY.month, TODAY.day, 8, 0, tzinfo=UTC).isoformat(),
        "include_receipts": True,
    }


if __name__ == "__main__":
    page = asyncio.run(build())
    PAGE.write_text(json.dumps(page, default=str, separators=(",", ":")), encoding="utf-8", newline="\n")
    print(f"{page['title']}\n{PAGE.stat().st_size / 1024:.0f} KB")
