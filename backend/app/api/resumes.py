import asyncio
import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import cast, delete, func, or_, select, Text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.bulk_parser import resolve_candidate_name
from app.ai.parser import OllamaServiceError, parse_resume_with_ai
from app.core.auth import get_current_user, require_role
from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.runtime_settings import get_ai_settings
from app.models.models import Resume, UploadBatch, User
from app.worker.pipeline_worker import get_pipeline_counts, run_backfill

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/resumes", tags=["Resumes"])

ALLOWED_EXTENSIONS = {".pdf", ".docx"}
STREAM_CHUNK_SIZE = 1024 * 1024  # 1 MB


class StatusUpdate(BaseModel):
    status: str  # new | shortlisted | selected | rejected


class BulkDeleteRequest(BaseModel):
    ids: list[int] | None = None
    select_all: bool = False
    exclude_ids: list[int] = []
    status_filter: str | None = None
    search: str | None = None


def serialize_resume(r: Resume) -> dict:
    return {
        "id": r.id,
        "filename": r.filename,
        "candidate_name": r.candidate_name or r.filename or "Unknown",
        "email": r.email,
        "phone": r.phone,
        "skills": r.skills or [],
        "experience_years": r.experience_years or 0.0,
        "summary": r.summary or "",
        "status": r.status,
        "pipeline_status": r.pipeline_status or "enriched",
        "pipeline_error": r.pipeline_error,
        "batch_id": r.batch_id,
        "has_embedding": r.embedding is not None,
        "uploaded_at": r.uploaded_at.isoformat() if r.uploaded_at else None,
    }


def _safe_remove(path: str) -> None:
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError as exc:
        logger.warning("[UPLOAD] Could not remove temp file %s: %s", path, exc)


async def _stream_upload_and_hash(upload: UploadFile, target_path: str) -> tuple[str, int]:
    """Stream an UploadFile directly to disk off the event loop while computing SHA-256."""
    hasher = hashlib.sha256()
    total_bytes = 0
    abs_path = os.path.abspath(target_path)

    out = await asyncio.to_thread(open, abs_path, "wb")
    try:
        while True:
            chunk = await upload.read(STREAM_CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
            total_bytes += len(chunk)
            await asyncio.to_thread(out.write, chunk)
    finally:
        await asyncio.to_thread(out.close)
    return hasher.hexdigest(), total_bytes


async def _atomic_upsert_batch(
    db: AsyncSession,
    batch_id: str,
    accepted: int,
    duplicates: int,
    rejected: int,
    now: datetime,
) -> None:
    """Race-free PostgreSQL UPSERT for concurrent chunks sharing the same batch_id."""
    stmt = (
        pg_insert(UploadBatch)
        .values(
            batch_id=batch_id,
            total_accepted=accepted,
            duplicates=duplicates,
            rejected=rejected,
            created_at=now,
        )
        .on_conflict_do_update(
            index_elements=[UploadBatch.batch_id],
            set_={
                "total_accepted": UploadBatch.total_accepted + accepted,
                "duplicates": UploadBatch.duplicates + duplicates,
                "rejected": UploadBatch.rejected + rejected,
            },
        )
    )
    await db.execute(stmt)


@router.get("")
async def list_resumes(
    status_filter: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = select(Resume).order_by(Resume.uploaded_at.desc())
    if status_filter:
        query = query.where(Resume.status == status_filter)
    result = await db.scalars(query)
    return [serialize_resume(r) for r in result.all()]


@router.post("/upload")
async def upload_resume(
    file: UploadFile = File(...),
    _: User = Depends(require_role("admin", "sales")),
):
    """Fast, non-blocking upload endpoint (100% backward-compatible with frontend/).

    Strictly validates, streams to disk with SHA-256 hash, deduplicates, and inserts
    a 'pending' row for the persistent background worker (zero OCR/parsing/Ollama here).
    """
    orig_name = os.path.basename(file.filename or "resume")
    ext = os.path.splitext(orig_name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        logger.warning("[UPLOAD][REJECTED] %s: unsupported extension '%s'", orig_name, ext)
        raise HTTPException(status_code=400, detail="Only .pdf and .docx files are allowed")

    bulk_dir = os.path.abspath(os.path.join(settings.UPLOAD_INCOMING_DIR, "bulk"))
    await asyncio.to_thread(os.makedirs, bulk_dir, exist_ok=True)
    safe_name = f"bulk_{uuid.uuid4().hex[:12]}_{orig_name}"
    saved_path = os.path.join(bulk_dir, safe_name)

    # Stream to disk FIRST without holding any DB connection open.
    try:
        content_hash, size = await _stream_upload_and_hash(file, saved_path)
    except Exception as exc:
        await asyncio.to_thread(_safe_remove, saved_path)
        logger.exception("[UPLOAD][FAIL] %s: disk write failed: %s", orig_name, exc)
        raise HTTPException(status_code=500, detail=f"Failed to save {orig_name}") from exc

    if size == 0:
        await asyncio.to_thread(_safe_remove, saved_path)
        logger.warning("[UPLOAD][REJECTED] %s: empty file (0 bytes)", orig_name)
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    # Open a brief DB session only for dedup check + insert + commit.
    now = datetime.now(timezone.utc)
    try:
        async with AsyncSessionLocal() as db:
            existing = await db.scalar(
                select(Resume).where(Resume.content_hash == content_hash).limit(1)
            )
            if existing is not None:
                # Re-queue duplicate if it previously failed or is missing an embedding.
                if existing.pipeline_status == "failed" or existing.embedding is None:
                    existing.file_path = saved_path
                    existing.pipeline_status = "pending"
                    existing.pipeline_error = None
                    existing.updated_at = now
                    await db.commit()
                    await db.refresh(existing)
                    print(f"[UPLOAD][REQUEUED] #{existing.id} '{orig_name}'", flush=True)
                    return serialize_resume(existing)
                await asyncio.to_thread(_safe_remove, saved_path)
                logger.info("[UPLOAD][DUPLICATE] %s matches existing resume #%s", orig_name, existing.id)
                return serialize_resume(existing)

            resume = Resume(
                filename=orig_name[:255],
                file_path=saved_path,
                candidate_name=orig_name[:255],  # Temporary placeholder until worker extracts real name
                raw_text="",
                skills=[],
                experience_years=0.0,
                summary="",
                embedding=None,
                status="new",
                content_hash=content_hash,
                pipeline_status="pending",
                uploaded_at=now,
                updated_at=now,
            )
            db.add(resume)
            await db.commit()
            await db.refresh(resume)
            print(f"[UPLOAD] Queued #{resume.id} '{orig_name}' (pending background parse + Ollama)", flush=True)
            return serialize_resume(resume)
    except Exception as exc:
        await asyncio.to_thread(_safe_remove, saved_path)
        logger.exception("[UPLOAD][FAIL] %s: database insert failed: %s", orig_name, exc)
        raise HTTPException(status_code=500, detail=f"Database error saving {orig_name}") from exc


@router.post("/bulk-upload", status_code=status.HTTP_202_ACCEPTED)
async def bulk_upload_resumes(
    files: list[UploadFile] = File(...),
    batch_id: str | None = Form(default=None),
    _: User = Depends(require_role("admin", "sales")),
):
    """Fast 202 Accepted bulk ingest.

    Streams files to uploads/incoming/bulk without holding a DB connection open,
    deduplicates by SHA-256 content hash, and atomically bulk-inserts pending rows.
    """
    resolved_batch_id = (batch_id or uuid.uuid4().hex).strip()[:64]
    bulk_dir = os.path.abspath(os.path.join(settings.UPLOAD_INCOMING_DIR, "bulk"))
    await asyncio.to_thread(os.makedirs, bulk_dir, exist_ok=True)

    staged: list[tuple[str, str, str]] = []  # (filename, saved_path, content_hash)
    rejected = 0

    for upload in files:
        orig_name = os.path.basename(upload.filename or "resume")
        ext = os.path.splitext(orig_name)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            logger.warning("[BULK][REJECTED] %s: unsupported extension '%s'", orig_name, ext)
            rejected += 1
            continue

        safe_name = f"bulk_{resolved_batch_id[:8]}_{uuid.uuid4().hex[:8]}_{orig_name}"
        saved_path = os.path.join(bulk_dir, safe_name)
        try:
            content_hash, size = await _stream_upload_and_hash(upload, saved_path)
        except Exception as exc:
            await asyncio.to_thread(_safe_remove, saved_path)
            logger.exception("[BULK][FAIL] %s: disk write failed: %s", orig_name, exc)
            rejected += 1
            continue

        if size == 0:
            await asyncio.to_thread(_safe_remove, saved_path)
            logger.warning("[BULK][REJECTED] %s: empty file (0 bytes)", orig_name)
            rejected += 1
            continue

        staged.append((orig_name, saved_path, content_hash))

    # Deduplicate within this chunk first.
    unique_staged: list[tuple[str, str, str]] = []
    seen_in_chunk: set[str] = set()
    duplicates = 0

    for orig_name, saved_path, content_hash in staged:
        if content_hash in seen_in_chunk:
            duplicates += 1
            await asyncio.to_thread(_safe_remove, saved_path)
            continue
        seen_in_chunk.add(content_hash)
        unique_staged.append((orig_name, saved_path, content_hash))

    # Now open a brief DB session ONLY for dedup check + batched insert + atomic upsert.
    now = datetime.now(timezone.utc)
    to_insert: list[Resume] = []
    try:
        async with AsyncSessionLocal() as db:
            existing_hashes: set[str] = set()
            if seen_in_chunk:
                rows = await db.scalars(
                    select(Resume.content_hash).where(Resume.content_hash.in_(list(seen_in_chunk)))
                )
                existing_hashes = {h for h in rows.all() if h}

            for orig_name, saved_path, content_hash in unique_staged:
                if content_hash in existing_hashes:
                    duplicates += 1
                    await asyncio.to_thread(_safe_remove, saved_path)
                    continue
                to_insert.append(
                    Resume(
                        filename=orig_name[:255],
                        file_path=saved_path,
                        candidate_name=orig_name[:255],  # Temporary placeholder until worker extracts real name
                        raw_text="",
                        skills=[],
                        experience_years=0.0,
                        summary="",
                        embedding=None,
                        status="new",
                        content_hash=content_hash,
                        batch_id=resolved_batch_id,
                        pipeline_status="pending",
                        uploaded_at=now,
                        updated_at=now,
                    )
                )

            await _atomic_upsert_batch(db, resolved_batch_id, len(to_insert), duplicates, rejected, now)
            if to_insert:
                db.add_all(to_insert)
            await db.commit()
    except Exception as exc:
        for _, saved_path, _ in unique_staged:
            await asyncio.to_thread(_safe_remove, saved_path)
        logger.exception("[BULK][FAIL] batch=%s database error: %s", resolved_batch_id, exc)
        raise HTTPException(status_code=500, detail="Database error during bulk ingest") from exc

    print(
        f"[BULK] batch={resolved_batch_id} | accepted={len(to_insert)} | "
        f"duplicates={duplicates} | rejected={rejected}",
        flush=True,
    )
    return {
        "accepted": len(to_insert),
        "duplicates": duplicates,
        "rejected": rejected,
        "batch_id": resolved_batch_id,
    }


@router.get("/batches/{batch_id}/stream")
async def stream_batch_progress(
    batch_id: str,
    _: User = Depends(get_current_user),
):
    """Authenticated SSE stream emitting live batch processing counts every ~500ms."""

    async def event_generator():
        empty_ticks = 0
        while True:
            async with AsyncSessionLocal() as db:
                counts_rows = await db.execute(
                    select(Resume.pipeline_status, func.count(Resume.id))
                    .where(Resume.batch_id == batch_id)
                    .group_by(Resume.pipeline_status)
                )
                counts = {row[0]: int(row[1]) for row in counts_rows.all()}

                recent_rows = (
                    await db.scalars(
                        select(Resume)
                        .where(Resume.batch_id == batch_id)
                        .order_by(Resume.updated_at.desc(), Resume.id.desc())
                        .limit(20)
                    )
                ).all()

                batch = await db.scalar(select(UploadBatch).where(UploadBatch.batch_id == batch_id))

            pending = counts.get("pending", 0)
            processing = counts.get("processing", 0)
            parsed = counts.get("parsed", 0)
            embedded = counts.get("embedded", 0)
            enriched = counts.get("enriched", 0)
            failed = counts.get("failed", 0)
            total = pending + processing + parsed + embedded + enriched + failed

            payload = {
                "batch_id": batch_id,
                "total": total,
                "pending": pending,
                "processing": processing,
                "parsed": parsed,
                "embedded": embedded,
                "enriched": enriched,
                "failed": failed,
                "duplicates": batch.duplicates if batch else 0,
                "recent_files": [
                    {
                        "id": r.id,
                        "filename": r.filename,
                        "candidate_name": r.candidate_name,
                        "pipeline_status": r.pipeline_status,
                        "pipeline_error": r.pipeline_error,
                        "skills_count": len(r.skills or []),
                    }
                    for r in recent_rows
                ],
            }

            yield f"data: {json.dumps(payload)}\n\n"

            if total == 0:
                empty_ticks += 1
                if batch is not None or empty_ticks >= 10:
                    yield f"event: done\ndata: {json.dumps(payload)}\n\n"
                    break
            elif pending == 0 and processing == 0 and parsed == 0:
                yield f"event: done\ndata: {json.dumps(payload)}\n\n"
                break

            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/{resume_id}/enrich")
async def enrich_resume(
    resume_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """On-demand Ollama LLM structured enrichment for embedded bulk resumes."""
    resume = await db.scalar(select(Resume).where(Resume.id == resume_id))
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    if not (resume.raw_text or "").strip():
        raise HTTPException(status_code=400, detail="Resume has no extracted text to enrich")

    ai_settings = await get_ai_settings(db)
    try:
        enriched = await parse_resume_with_ai(resume.raw_text[:12000], ai_settings.chat_model)
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    resume.candidate_name = resolve_candidate_name(
        str(enriched.get("candidate_name") or "").strip(),
        resume.filename,
        fallback=resume.candidate_name or "",
    )
    if isinstance(enriched.get("skills"), list) and enriched["skills"]:
        resume.skills = enriched["skills"]
    try:
        exp = float(enriched.get("experience_years", resume.experience_years or 0.0))
        if exp >= 0:
            resume.experience_years = exp
    except (TypeError, ValueError):
        pass
    if enriched.get("summary"):
        resume.summary = str(enriched["summary"])

    resume.pipeline_status = "enriched"
    resume.pipeline_error = None
    resume.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(resume)

    return serialize_resume(resume)


class BackfillRequest(BaseModel):
    include_failed: bool = True


@router.post("/backfill")
async def trigger_backfill(
    body: BackfillRequest = BackfillRequest(),
    _: User = Depends(require_role("admin")),
):
    """Queue existing pending/failed/missing-embedding/filename-placeholder resumes."""
    requeued = await run_backfill(include_failed=body.include_failed)
    counts = await get_pipeline_counts()
    return {"requeued": requeued, "counts": counts}


@router.get("/pipeline-status")
async def pipeline_status(
    _: User = Depends(get_current_user),
):
    """Return live counts across every background pipeline stage."""
    return await get_pipeline_counts()


@router.post("/bulk-delete")
async def bulk_delete_resumes(
    body: BulkDeleteRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    """Bulk-delete selected resumes (by IDs or select_all + exclude_ids).

    Matches the same admin RBAC permission as DELETE /api/resumes/{resume_id}.
    Deletes DB records in chunked bulk queries and removes files from disk
    (missing files are ignored safely).
    """
    if body.select_all:
        query = select(Resume.id, Resume.file_path)
        if body.status_filter and body.status_filter != "all":
            query = query.where(Resume.status == body.status_filter)
        if body.search and body.search.strip():
            term = f"%{body.search.strip()}%"
            query = query.where(
                or_(
                    Resume.candidate_name.ilike(term),
                    Resume.filename.ilike(term),
                    cast(Resume.skills, Text).ilike(term),
                )
            )
        if body.exclude_ids:
            query = query.where(Resume.id.not_in(body.exclude_ids))
    else:
        ids = list(dict.fromkeys(body.ids or []))
        if not ids:
            return {"deleted_count": 0, "failed_ids": []}
        query = select(Resume.id, Resume.file_path).where(Resume.id.in_(ids))

    rows = (await db.execute(query)).all()
    if not rows:
        return {"deleted_count": 0, "failed_ids": []}

    chunk_size = 500
    deleted_count = 0
    failed_ids: list[int] = []
    files_to_remove: list[str] = []

    for i in range(0, len(rows), chunk_size):
        chunk = rows[i : i + chunk_size]
        chunk_ids = [int(r[0]) for r in chunk]
        try:
            result = await db.execute(delete(Resume).where(Resume.id.in_(chunk_ids)))
            await db.commit()
            deleted_count += result.rowcount or len(chunk_ids)
            files_to_remove.extend(r[1] for r in chunk if r[1])
        except Exception as exc:
            await db.rollback()
            logger.exception("[BULK DELETE][FAIL] chunk=%s: %s", chunk_ids[:5], exc)
            failed_ids.extend(chunk_ids)

    for path in files_to_remove:
        await asyncio.to_thread(_safe_remove, path)

    print(f"[BULK DELETE] deleted={deleted_count} | failed={len(failed_ids)}")
    return {"deleted_count": deleted_count, "failed_ids": failed_ids}


@router.get("/{resume_id}/download")
async def download_resume(
    resume_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    resume = await db.scalar(select(Resume).where(Resume.id == resume_id))
    if not resume or not os.path.exists(resume.file_path):
        raise HTTPException(status_code=404, detail="Resume file not found")

    return FileResponse(path=resume.file_path, filename=resume.filename, media_type="application/octet-stream")


@router.patch("/{resume_id}/status")
async def update_resume_status(
    resume_id: int,
    body: StatusUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    valid_statuses = {"new", "shortlisted", "selected", "rejected"}
    if body.status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Status must be one of: {', '.join(valid_statuses)}")

    # Role rules: Sales -> shortlisted | Authority -> selected/rejected | Admin -> any
    if current_user.role == "sales" and body.status != "shortlisted":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sales can only mark candidates as shortlisted")
    if current_user.role == "authority" and body.status not in {"selected", "rejected"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Authority can only mark candidates as selected or rejected")

    resume = await db.scalar(select(Resume).where(Resume.id == resume_id))
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    resume.status = body.status
    await db.commit()
    await db.refresh(resume)
    return serialize_resume(resume)


@router.delete("/{resume_id}")
async def delete_resume(
    resume_id: int,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    resume = await db.scalar(select(Resume).where(Resume.id == resume_id))
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    await asyncio.to_thread(_safe_remove, resume.file_path)

    await db.delete(resume)
    await db.commit()
    return {"deleted": True, "id": resume_id}
