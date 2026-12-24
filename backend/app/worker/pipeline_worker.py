"""Persistent PostgreSQL-backed background worker for resume ingestion.

Pipeline stages:
  1. pending  -> processing -> parsed   (ThreadPoolExecutor: PyMuPDF/DOCX + regex; GIL-free C parser, safe on Windows uvicorn --reload)
  2. parsed   -> embedded               (Batched Ollama /api/embed -> pgvector)
  3. embedded -> enriched               (Background Ollama LLM: real candidate name,
                                         skills, summary, experience)

Stage 1 & Stage 2 are always prioritized so uploaded resumes become searchable FAST.
Per-file exceptions never crash or stall the loop; every state lives in PostgreSQL
so pending/parsed work survives uvicorn reloads and restarts.
"""

from __future__ import annotations

import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import func, or_, select, update

from app.ai.bulk_parser import _is_valid_person_name, needs_ocr_pdf, parse_resume_file_fast, resolve_candidate_name
from app.ai.parser import OllamaServiceError, generate_embedding, generate_embeddings_batch, parse_resume_with_ai
from app.core.database import AsyncSessionLocal
from app.core.runtime_settings import get_ai_settings
from app.models.models import Resume

logger = logging.getLogger(__name__)

PARSE_BATCH_SIZE = 32
PARSE_FILE_TIMEOUT = 180.0
OCR_MAX_CONCURRENCY = 2
EMBED_BATCH_SIZE = 32
IDLE_POLL_SECONDS = 0.75
OLLAMA_RETRY_SECONDS = 4.0
MAX_EMBED_ATTEMPTS = 3
MAX_ENRICH_ATTEMPTS = 2

_worker_task: asyncio.Task | None = None
_stop_event: asyncio.Event | None = None
_executor: ThreadPoolExecutor | None = None
_ocr_semaphore: asyncio.Semaphore | None = None
_ocr_semaphore_loop: asyncio.AbstractEventLoop | None = None
_embed_attempts: dict[int, int] = {}
_enrich_attempts: dict[int, int] = {}


def _get_ocr_semaphore() -> asyncio.Semaphore:
    global _ocr_semaphore, _ocr_semaphore_loop
    loop = asyncio.get_running_loop()
    if _ocr_semaphore is None or _ocr_semaphore_loop is not loop:
        _ocr_semaphore = asyncio.Semaphore(OCR_MAX_CONCURRENCY)
        _ocr_semaphore_loop = loop
    return _ocr_semaphore


def _emit(msg: str) -> None:
    print(msg, flush=True)


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        workers = max(2, min(os.cpu_count() or 4, 8))
        _executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="resume-parse")
    return _executor


def _reset_executor() -> None:
    global _executor
    if _executor is not None:
        try:
            _executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        _executor = None


async def get_pipeline_counts() -> dict[str, int]:
    async with AsyncSessionLocal() as db:
        rows = await db.execute(
            select(Resume.pipeline_status, func.count(Resume.id)).group_by(Resume.pipeline_status)
        )
        counts = {row[0]: int(row[1]) for row in rows.all()}
    pending = counts.get("pending", 0)
    processing = counts.get("processing", 0)
    parsed = counts.get("parsed", 0)
    embedded = counts.get("embedded", 0)
    enriched = counts.get("enriched", 0)
    failed = counts.get("failed", 0)
    return {
        "uploaded": pending + processing + parsed + embedded + enriched + failed,
        "pending": pending + processing,
        "parsed": parsed,
        "embedded": embedded,
        "enriched": enriched,
        "failed": failed,
    }


async def _log_progress(tag: str = "PIPELINE") -> None:
    try:
        c = await get_pipeline_counts()
    except Exception:
        return
    _emit(
        f"[{tag}] Uploaded: {c['uploaded']} | Pending: {c['pending']} | Parsed: {c['parsed']} | "
        f"Embedded: {c['embedded']} | Ollama Renamed/Enriched: {c['enriched']} | Failed: {c['failed']}"
    )


async def run_backfill(include_failed: bool = False) -> dict[str, int]:
    """Queue existing resumes that need recovery/re-parsing/embedding/renaming.

    Safe to call on startup (with include_failed=False) or manually via
    POST /api/resumes/backfill / backend/scripts/backfill_resumes.py.
    """
    now = datetime.now(timezone.utc)
    counts = {
        "recovered_processing": 0,
        "requeued_failed": 0,
        "requeued_missing_text": 0,
        "requeued_missing_embedding": 0,
        "requeued_filename_as_name": 0,
    }

    async with AsyncSessionLocal() as db:
        # 1. Rows stranded in 'processing' after restart/reload.
        res = await db.execute(
            update(Resume)
            .where(Resume.pipeline_status == "processing")
            .values(pipeline_status="pending", updated_at=now)
        )
        counts["recovered_processing"] = res.rowcount or 0

        # 2. Optionally retry previously failed rows.
        if include_failed:
            res = await db.execute(
                update(Resume)
                .where(Resume.pipeline_status == "failed")
                .values(pipeline_status="pending", pipeline_error=None, updated_at=now)
            )
            counts["requeued_failed"] = res.rowcount or 0
            _embed_attempts.clear()
            _enrich_attempts.clear()

        # 3. Rows missing embedding AND missing raw_text -> Stage 1 ('pending').
        res = await db.execute(
            update(Resume)
            .where(
                Resume.embedding.is_(None),
                or_(Resume.raw_text.is_(None), func.trim(Resume.raw_text) == ""),
                Resume.pipeline_status.notin_(["pending", "processing", "failed"]),
            )
            .values(pipeline_status="pending", pipeline_error=None, updated_at=now)
        )
        counts["requeued_missing_text"] = res.rowcount or 0

        # 4. Rows missing embedding WITH raw_text present -> Stage 2 ('parsed').
        res = await db.execute(
            update(Resume)
            .where(
                Resume.embedding.is_(None),
                Resume.raw_text.is_not(None),
                func.trim(Resume.raw_text) != "",
                Resume.pipeline_status.notin_(["pending", "processing", "parsed", "failed"]),
            )
            .values(pipeline_status="parsed", pipeline_error=None, updated_at=now)
        )
        counts["requeued_missing_embedding"] = res.rowcount or 0

        # 5. Rows already embedded whose display name is still a filename/placeholder -> Stage 3 ('embedded').
        res = await db.execute(
            update(Resume)
            .where(
                Resume.embedding.is_not(None),
                Resume.pipeline_status == "enriched",
                or_(
                    Resume.candidate_name == Resume.filename,
                    Resume.candidate_name.is_(None),
                    func.trim(Resume.candidate_name) == "",
                    func.lower(Resume.candidate_name).in_(["unknown", "pending...", "n/a"]),
                ),
            )
            .values(pipeline_status="embedded", updated_at=now)
        )
        counts["requeued_filename_as_name"] = res.rowcount or 0

        await db.commit()

    total_queued = sum(counts.values())
    if total_queued > 0 or include_failed:
        _emit(
            f"[BACKFILL] Re-queued {total_queued} resume(s) "
            f"(processing={counts['recovered_processing']}, failed={counts['requeued_failed']}, "
            f"no_text={counts['requeued_missing_text']}, no_emb={counts['requeued_missing_embedding']}, "
            f"filename_name={counts['requeued_filename_as_name']})"
        )
    return counts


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

    async def _parse_one(resume_id: int, file_path: str, filename: str):
        try:
            executor = _get_executor()
            is_scanned = await loop.run_in_executor(executor, needs_ocr_pdf, file_path)
            if is_scanned:
                # Throttle ONLY scanned PDFs (max 1-2 concurrent) so CPU isn't thrashed
                # and the timeout only measures active OCR work, never queue wait time!
                sem = _get_ocr_semaphore()
                async with sem:
                    data = await asyncio.wait_for(
                        loop.run_in_executor(executor, parse_resume_file_fast, file_path, filename),
                        timeout=PARSE_FILE_TIMEOUT,
                    )
            else:
                # Fast native-text PDFs/DOCX run unthrottled across all parser threads.
                data = await asyncio.wait_for(
                    loop.run_in_executor(executor, parse_resume_file_fast, file_path, filename),
                    timeout=30.0,
                )
            return resume_id, filename, data, None
        except asyncio.TimeoutError:
            return resume_id, filename, None, f"Parse timed out after {PARSE_FILE_TIMEOUT:.0f}s"
        except Exception as exc:
            return resume_id, filename, None, str(exc)[:500]

    results = await asyncio.gather(*(_parse_one(rid, fp, fn) for rid, fp, fn in items))

    now = datetime.now(timezone.utc)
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
                _emit(f"[STAGE 1 - PARSE][FAIL] #{rid} '{filename}': {reason}")
                continue
            raw_text = data["raw_text"]
            if not raw_text.strip():
                reason = "No extractable text found (native + RapidOCR returned empty text)."
                row.pipeline_status = "failed"
                row.pipeline_error = reason
                _emit(f"[STAGE 1 - PARSE][FAIL] #{rid} '{filename}': {reason}")
                continue
            ocr_note = f" (OCR: {data['ocr_pages']} pg)" if data.get("ocr_pages") else ""
            if ocr_note:
                _emit(f"[STAGE 1 - PARSE][OK] #{rid} '{filename}' -> '{data['candidate_name']}'{ocr_note}")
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
    """Stage 2: Batch-embed parsed resumes via Ollama /api/embed with per-file fault isolation."""
    async with AsyncSessionLocal() as db:
        ai_settings = await get_ai_settings(db)
        rows = (
            await db.scalars(
                select(Resume)
                .where(Resume.pipeline_status == "parsed")
                .order_by(Resume.id.asc())
                .limit(EMBED_BATCH_SIZE)
            )
        ).all()
        if not rows:
            return 0, False

        # Promote any rows that already have embeddings straight to 'embedded'.
        already_embedded = [r.id for r in rows if r.embedding is not None]
        if already_embedded:
            await db.execute(
                update(Resume)
                .where(Resume.id.in_(already_embedded))
                .values(pipeline_status="embedded", updated_at=datetime.now(timezone.utc))
            )
            await db.commit()

        to_embed = [r for r in rows if r.embedding is None]
        if not to_embed:
            return len(already_embedded), False

        row_ids = [r.id for r in to_embed]
        filenames = [r.filename for r in to_embed]
        texts = [r.raw_text or r.summary or r.filename for r in to_embed]

    # Fast path: single batched request to Ollama /api/embed.
    vectors_by_id: dict[int, list[float]] = {}
    failed_by_id: dict[int, str] = {}
    ollama_down = False

    try:
        vectors = await generate_embeddings_batch(texts, ai_settings.embed_model, keep_alive="15m")
        for rid, vec in zip(row_ids, vectors):
            vectors_by_id[rid] = vec
    except OllamaServiceError as batch_exc:
        if "unavailable" in batch_exc.detail.lower():
            _emit(f"[STAGE 2 - EMBED][DEFERRED] Ollama unavailable: {batch_exc.detail}")
            return len(already_embedded), True

        # Isolate the bad resume(s) instead of letting 1 corrupt record block all 32.
        _emit(
            f"[STAGE 2 - EMBED][ISOLATING] Batch of {len(row_ids)} failed "
            f"({batch_exc.detail}); retrying individually."
        )
        for rid, fname, txt in zip(row_ids, filenames, texts):
            try:
                vectors_by_id[rid] = await generate_embedding(txt, ai_settings.embed_model)
            except OllamaServiceError as single_exc:
                if "unavailable" in single_exc.detail.lower():
                    ollama_down = True
                    break
                attempts = _embed_attempts.get(rid, 0) + 1
                _embed_attempts[rid] = attempts
                if attempts >= MAX_EMBED_ATTEMPTS:
                    failed_by_id[rid] = single_exc.detail
                _emit(
                    f"[STAGE 2 - EMBED][WARN] #{rid} '{fname}' "
                    f"(attempt {attempts}/{MAX_EMBED_ATTEMPTS}): {single_exc.detail}"
                )
    except Exception as exc:
        logger.exception("Unexpected error during batch embedding")
        _emit(f"[STAGE 2 - EMBED][FAIL] {exc}")
        return len(already_embedded), True

    if vectors_by_id or failed_by_id:
        now = datetime.now(timezone.utc)
        touch_ids = list(vectors_by_id.keys()) + list(failed_by_id.keys())
        async with AsyncSessionLocal() as db:
            db_rows = {
                r.id: r
                for r in (await db.scalars(select(Resume).where(Resume.id.in_(touch_ids)))).all()
            }
            for rid, vec in vectors_by_id.items():
                row = db_rows.get(rid)
                if not row:
                    continue
                row.embedding = vec
                row.pipeline_status = "embedded"
                row.pipeline_error = None
                row.updated_at = now
                _embed_attempts.pop(rid, None)
            for rid, reason in failed_by_id.items():
                row = db_rows.get(rid)
                if not row:
                    continue
                row.pipeline_status = "failed"
                row.pipeline_error = f"Embedding failed: {reason}"[:500]
                row.updated_at = now
                _embed_attempts.pop(rid, None)
                _emit(f"[STAGE 2 - EMBED][FAIL] #{rid} '{row.filename}': {reason}")
            await db.commit()

        await _log_progress("STAGE 2 - EMBEDDED")

    return len(already_embedded) + len(vectors_by_id), ollama_down


async def _run_enrich_stage() -> int:
    """Stage 3: Run Ollama LLM asynchronously to extract real candidate name, skills,
    summary, and experience — keeping original PDF/DOCX filename in `filename`.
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
        raw_text = (candidate.raw_text or "").strip()[:10000]

    if not raw_text:
        _enrich_attempts[resume_id] = MAX_ENRICH_ATTEMPTS
        return 0

    try:
        enriched = await parse_resume_with_ai(raw_text, ai_settings.chat_model)
    except OllamaServiceError as exc:
        attempts = _enrich_attempts.get(resume_id, 0) + 1
        _enrich_attempts[resume_id] = attempts
        _emit(
            f"[STAGE 3 - OLLAMA][WARN] #{resume_id} '{orig_filename}' "
            f"(attempt {attempts}/{MAX_ENRICH_ATTEMPTS}): {exc.detail}"
        )
        return 0
    except Exception as exc:
        attempts = _enrich_attempts.get(resume_id, 0) + 1
        _enrich_attempts[resume_id] = attempts
        logger.exception("Unexpected error enriching resume %s", resume_id)
        _emit(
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
        # Validate LLM output (reject junk/headers/placeholders), split glued names,
        # and fall back to cleaned filename (if valid) or previous valid Stage 1 name.
        candidate_resolved = resolve_candidate_name(
            new_name, orig_filename, fallback=old_name or ""
        )
        if _is_valid_person_name(candidate_resolved):
            row.candidate_name = candidate_resolved
        elif old_name and _is_valid_person_name(old_name):
            row.candidate_name = old_name
        else:
            row.candidate_name = orig_filename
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
        _emit(
            f"[STAGE 3 - OLLAMA] Renamed/Enriched #{resume_id} '{orig_filename}': "
            f"'{old_name}' -> '{row.candidate_name}'"
        )

    await _log_progress("PIPELINE")
    return 1


async def _worker_loop(stop_event: asyncio.Event) -> None:
    _emit("[PIPELINE] Background resume pipeline worker started.")
    try:
        await run_backfill(include_failed=False)
        await _log_progress("PIPELINE STARTUP")
    except Exception:
        logger.exception("Startup backfill failed")

    while not stop_event.is_set():
        try:
            parsed_count = await _run_parse_stage()
            embedded_count, embed_error = await _run_embed_stage()

            # Always finish Stage 1 & Stage 2 before running Stage 3 LLM work.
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

    _emit("[PIPELINE] Background resume pipeline worker stopped.")


def start_pipeline_worker() -> None:
    global _worker_task, _stop_event
    if _worker_task is not None and not _worker_task.done():
        return
    _stop_event = asyncio.Event()
    _worker_task = asyncio.create_task(_worker_loop(_stop_event))


async def stop_pipeline_worker() -> None:
    global _worker_task, _stop_event
    if _stop_event is not None:
        _stop_event.set()
    if _worker_task is not None:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
    _reset_executor()
