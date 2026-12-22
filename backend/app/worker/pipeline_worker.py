"""Persistent PostgreSQL-backed background worker for resume ingestion.

Pipeline stages:
  1. pending  -> processing -> parsed   (ProcessPoolExecutor: PyMuPDF/DOCX + regex)
  2. parsed   -> embedded               (Batched Ollama /api/embed -> pgvector)
  3. embedded -> enriched               (Background Ollama LLM: real candidate name,
                                         skills, summary, experience)

Stage 1 & Stage 2 are always prioritized so uploaded resumes become searchable FAST.
Stage 3 runs continuously in the background afterward to replace placeholder filenames
with the candidate's real display name and full structured profile.
"""

from __future__ import annotations

import asyncio
import logging
import os
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import func, select, update

from app.ai.bulk_parser import parse_resume_file_fast
from app.ai.parser import OllamaServiceError, generate_embeddings_batch, parse_resume_with_ai
from app.core.database import AsyncSessionLocal
from app.core.runtime_settings import get_ai_settings
from app.models.models import Resume

logger = logging.getLogger(__name__)

PARSE_BATCH_SIZE = 32
EMBED_BATCH_SIZE = 48
IDLE_POLL_SECONDS = 0.75
OLLAMA_RETRY_SECONDS = 4.0
MAX_ENRICH_ATTEMPTS = 2

_worker_task: asyncio.Task | None = None
_stop_event: asyncio.Event | None = None
_executor: ProcessPoolExecutor | None = None
_enrich_attempts: dict[int, int] = {}


def _get_executor() -> ProcessPoolExecutor:
    global _executor
    if _executor is None:
        workers = max(1, min(os.cpu_count() or 2, 6))
        _executor = ProcessPoolExecutor(max_workers=workers)
    return _executor


async def _log_progress(tag: str = "PIPELINE") -> None:
    """Print clear live progress counters to the backend terminal."""
    try:
        async with AsyncSessionLocal() as db:
            rows = await db.execute(
                select(Resume.pipeline_status, func.count(Resume.id)).group_by(Resume.pipeline_status)
            )
            counts = {row[0]: int(row[1]) for row in rows.all()}
    except Exception:
        return

    pending = counts.get("pending", 0) + counts.get("processing", 0)
    parsed = counts.get("parsed", 0)
    embedded = counts.get("embedded", 0)
    enriched = counts.get("enriched", 0)
    failed = counts.get("failed", 0)
    total = pending + parsed + embedded + enriched + failed
    print(
        f"[{tag}] Total/Uploaded: {total} | Pending: {pending} | Parsed: {parsed} | "
        f"Embedded: {embedded} | Ollama Renamed/Enriched: {enriched} | Failed: {failed}"
    )


async def _recover_stuck_rows() -> None:
    """Reset any rows left in 'processing' by a reload/restart back to 'pending'."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            update(Resume)
            .where(Resume.pipeline_status == "processing")
            .values(pipeline_status="pending", updated_at=datetime.now(timezone.utc))
        )
        await db.commit()
        if result.rowcount:
            print(f"[PIPELINE] Recovered {result.rowcount} resume(s) stuck in 'processing' back to 'pending'.")


async def _run_parse_stage() -> int:
    """Stage 1: Claim pending rows, extract text + regex metadata in parallel CPU processes."""
    async with AsyncSessionLocal() as db:
        rows = (
            await db.scalars(
                select(Resume)
                .where(Resume.pipeline_status == "pending")
                .order_by(Resume.id.asc())
                .limit(PARSE_BATCH_SIZE)
                .with_for_update(skip_locked=True)
            )
        ).all()
        if not rows:
            return 0

        now = datetime.now(timezone.utc)
        for row in rows:
            row.pipeline_status = "processing"
            row.updated_at = now
        await db.commit()

        items = [(row.id, row.file_path, row.filename) for row in rows]

    loop = asyncio.get_running_loop()
    executor = _get_executor()

    async def _parse_one(resume_id: int, file_path: str, filename: str):
        try:
            data = await loop.run_in_executor(executor, parse_resume_file_fast, file_path, filename)
            return resume_id, filename, data, None
        except Exception as exc:
            return resume_id, filename, None, str(exc)[:500]

    results = await asyncio.gather(*(_parse_one(rid, fp, fn) for rid, fp, fn in items))

    now = datetime.now(timezone.utc)
    failed_now = 0
    async with AsyncSessionLocal() as db:
        id_list = [rid for rid, _, _, _ in results]
        db_rows = {
            r.id: r
            for r in (await db.scalars(select(Resume).where(Resume.id.in_(id_list)))).all()
        }
        for rid, filename, data, err in results:
            row = db_rows.get(rid)
            if not row:
                continue
            row.updated_at = now
            if err or data is None:
                reason = err or "Failed to parse resume."
                row.pipeline_status = "failed"
                row.pipeline_error = reason
                failed_now += 1
                print(f"[PIPELINE][FAIL] #{rid} '{filename}': {reason}")
                continue
            raw_text = data["raw_text"]
            if not raw_text.strip():
                reason = "No extractable text found (scanned PDF without OCR available)."
                row.pipeline_status = "failed"
                row.pipeline_error = reason
                failed_now += 1
                print(f"[PIPELINE][FAIL] #{rid} '{filename}': {reason}")
                continue
            row.raw_text = raw_text
            row.candidate_name = data["candidate_name"] or row.filename
            row.email = data["email"]
            row.phone = data["phone"]
            row.skills = data["skills"]
            row.experience_years = data["experience_years"]
            row.summary = data["summary"]
            row.pipeline_status = "parsed"
            row.pipeline_error = None
        await db.commit()

    await _log_progress("STAGE 1 - PARSED")
    return len(results)


async def _run_embed_stage() -> tuple[int, bool]:
    """Stage 2: Batch-embed parsed resumes via Ollama /api/embed and write vectors in one commit."""
    async with AsyncSessionLocal() as db:
        ai_settings = await get_ai_settings(db)
        rows = (
            await db.scalars(
                select(Resume)
                .where(Resume.pipeline_status == "parsed", Resume.embedding.is_(None))
                .order_by(Resume.id.asc())
                .limit(EMBED_BATCH_SIZE)
            )
        ).all()
        if not rows:
            return 0, False
        row_ids = [r.id for r in rows]
        texts = [r.raw_text or r.summary or r.filename for r in rows]

    try:
        vectors = await generate_embeddings_batch(texts, ai_settings.embed_model, keep_alive="15m")
    except OllamaServiceError as exc:
        print(f"[STAGE 2 - EMBED][DEFERRED] ({exc.status_code}) {exc.detail}")
        return 0, True
    except Exception as exc:
        logger.exception("Unexpected error during batch embedding")
        print(f"[STAGE 2 - EMBED][FAIL] {exc}")
        return 0, True

    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        db_rows = {
            r.id: r
            for r in (await db.scalars(select(Resume).where(Resume.id.in_(row_ids)))).all()
        }
        updated = 0
        for rid, vec in zip(row_ids, vectors):
            row = db_rows.get(rid)
            if not row:
                continue
            row.embedding = vec
            row.pipeline_status = "embedded"
            row.pipeline_error = None
            row.updated_at = now
            updated += 1
        await db.commit()

    await _log_progress("STAGE 2 - EMBEDDED")
    return updated, False


async def _run_enrich_stage() -> int:
    """Stage 3: Asynchronously run Ollama LLM to extract the real candidate name,
    skills, experience, and summary — keeping the original PDF filename in `filename`.
    """
    async with AsyncSessionLocal() as db:
        candidates = (
            await db.scalars(
                select(Resume)
                .where(Resume.pipeline_status == "embedded")
                .order_by(Resume.id.asc())
                .limit(10)
            )
        ).all()
        candidate = next(
            (r for r in candidates if _enrich_attempts.get(r.id, 0) < MAX_ENRICH_ATTEMPTS),
            None,
        )
        if not candidate:
            return 0
        ai_settings = await get_ai_settings(db)
        resume_id = candidate.id
        orig_filename = candidate.filename
        raw_text = (candidate.raw_text or "").strip()[:12000]

    if not raw_text:
        _enrich_attempts[resume_id] = MAX_ENRICH_ATTEMPTS
        return 0

    try:
        enriched = await parse_resume_with_ai(raw_text, ai_settings.chat_model)
    except OllamaServiceError as exc:
        attempts = _enrich_attempts.get(resume_id, 0) + 1
        _enrich_attempts[resume_id] = attempts
        print(
            f"[STAGE 3 - OLLAMA][WARN] #{resume_id} '{orig_filename}' "
            f"(attempt {attempts}/{MAX_ENRICH_ATTEMPTS}): {exc.detail}"
        )
        return 0
    except Exception as exc:
        attempts = _enrich_attempts.get(resume_id, 0) + 1
        _enrich_attempts[resume_id] = attempts
        logger.exception("Unexpected error enriching resume %s", resume_id)
        print(
            f"[STAGE 3 - OLLAMA][FAIL] #{resume_id} '{orig_filename}' "
            f"(attempt {attempts}/{MAX_ENRICH_ATTEMPTS}): {exc}"
        )
        return 0

    new_name = str(enriched.get("candidate_name") or "").strip()[:255]
    async with AsyncSessionLocal() as db:
        row = await db.scalar(select(Resume).where(Resume.id == resume_id))
        if not row or row.pipeline_status != "embedded":
            return 0
        old_name = row.candidate_name
        if new_name and new_name.lower() not in {"unknown", "n/a", "none"}:
            row.candidate_name = new_name
        if isinstance(enriched.get("skills"), list) and enriched["skills"]:
            row.skills = enriched["skills"]
        try:
            exp = float(enriched.get("experience_years", row.experience_years or 0.0))
            if exp >= 0:
                row.experience_years = exp
        except (TypeError, ValueError):
            pass
        if enriched.get("summary"):
            row.summary = str(enriched["summary"])
        row.pipeline_status = "enriched"
        row.pipeline_error = None
        row.updated_at = datetime.now(timezone.utc)
        await db.commit()
        _enrich_attempts.pop(resume_id, None)
        print(f"[STAGE 3 - OLLAMA] Renamed/Enriched #{resume_id} '{orig_filename}': '{old_name}' -> '{row.candidate_name}'")

    await _log_progress("PIPELINE")
    return 1


async def _worker_loop(stop_event: asyncio.Event) -> None:
    print("[PIPELINE] Background resume pipeline worker started.")
    try:
        await _recover_stuck_rows()
    except Exception:
        logger.exception("Failed recovering stuck processing rows on startup")

    while not stop_event.is_set():
        try:
            parsed_count = await _run_parse_stage()
            embedded_count, embed_error = await _run_embed_stage()

            # Prioritize fast Stage 1 & Stage 2 so searchability never blocks.
            enriched_count = 0
            if parsed_count == 0 and embedded_count == 0 and not embed_error:
                enriched_count = await _run_enrich_stage()

            if embed_error:
                await asyncio.sleep(OLLAMA_RETRY_SECONDS)
            elif parsed_count == 0 and embedded_count == 0 and enriched_count == 0:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=IDLE_POLL_SECONDS)
                except asyncio.TimeoutError:
                    pass
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Pipeline worker iteration error")
            await asyncio.sleep(1.5)

    print("[PIPELINE] Background resume pipeline worker stopped.")


def start_pipeline_worker() -> None:
    global _worker_task, _stop_event
    if _worker_task is not None and not _worker_task.done():
        return
    _stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(_worker_loop(_stop_event))


async def stop_pipeline_worker() -> None:
    global _worker_task, _stop_event, _executor
    if _stop_event is not None:
        _stop_event.set()
    if _worker_task is not None:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
    if _executor is not None:
        _executor.shutdown(wait=False, cancel_futures=True)
        _executor = None
