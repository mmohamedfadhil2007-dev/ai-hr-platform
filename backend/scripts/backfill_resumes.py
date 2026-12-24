r"""One-time CLI backfill script for existing resumes.

Usage (from F:\PROJECTS\efforts-1\backend):
    py scripts/backfill_resumes.py
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.database import engine, init_db
from app.worker.pipeline_worker import get_pipeline_counts, run_backfill


async def main() -> None:
    await init_db()
    before = await get_pipeline_counts()
    print("Before backfill:", before, flush=True)
    requeued = await run_backfill(include_failed=True)
    after = await get_pipeline_counts()
    print("Re-queued:", requeued, flush=True)
    print("After backfill:", after, flush=True)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
