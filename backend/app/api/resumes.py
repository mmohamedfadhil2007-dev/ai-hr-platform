import asyncio
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.parser import OllamaServiceError, parse_resume_with_ai, process_resume
from app.core.auth import get_current_user, require_role
from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.runtime_settings import get_ai_settings
from app.models.models import Resume, UploadBatch, User

router = APIRouter(prefix="/api/resumes", tags=["Resumes"])

ALLOWED_EXTENSIONS = {".pdf", ".docx"}
STREAM_CHUNK_SIZE = 1024 * 1024  # 1 MB


class StatusUpdate(BaseModel):
    status: str  # new | shortlisted | selected | rejected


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


def _write_file(path: str, content: bytes) -> None:
    with open(path, "wb") as buffer:
        buffer.write(content)


async def _stream_upload_and_hash(upload: UploadFile, target_path: str) -> tuple[str, int]:
    """Stream an UploadFile directly to disk in chunks while computing SHA-256."""
    hasher = hashlib.sha256()
    total_bytes = 0
    with open(target_path, "wb") as out:
        while True:
            chunk = await upload.read(STREAM_CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
            total_bytes += len(chunk)
            await asyncio.to_thread(out.write, chunk)
    return hasher.hexdigest(), total_bytes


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
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin", "sales")),
):
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only .pdf and .docx files are allowed")

    await asyncio.to_thread(os.makedirs, settings.UPLOAD_PROCESSED_DIR, exist_ok=True)
    safe_name = f"{uuid.uuid4().hex[:8]}_{os.path.basename(file.filename)}"
    saved_path = os.path.join(settings.UPLOAD_PROCESSED_DIR, safe_name)

    file_content = await file.read()
    content_hash = hashlib.sha256(file_content).hexdigest()
    await asyncio.to_thread(_write_file, saved_path, file_content)

    ai_settings = await get_ai_settings(db)
    try:
        parsed_data = await process_resume(saved_path, ai_settings.chat_model, ai_settings.embed_model)
    except OllamaServiceError as exc:
        if os.path.exists(saved_path):
            await asyncio.to_thread(os.remove, saved_path)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    resume = Resume(
        filename=file.filename,
        file_path=saved_path,
        candidate_name=parsed_data["candidate_name"],
        raw_text=parsed_data["raw_text"],
        skills=parsed_data["skills"],
        experience_years=parsed_data["experience_years"],
        summary=parsed_data["summary"],
        embedding=parsed_data["embedding"],
        status="new",
        content_hash=content_hash,
        pipeline_status="enriched",
    )

    db.add(resume)
    await db.commit()
    await db.refresh(resume)

    return serialize_resume(resume)


@router.post("/bulk-upload", status_code=status.HTTP_202_ACCEPTED)
async def bulk_upload_resumes(
    files: list[UploadFile] = File(...),
    batch_id: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin", "sales")),
):
    """Fast 202 Accepted bulk ingest.

    Streams files to uploads/incoming/bulk, deduplicates by SHA-256 content hash,
    and bulk-inserts pending rows for the persistent background worker.
    """
    resolved_batch_id = (batch_id or uuid.uuid4().hex).strip()[:64]
    bulk_dir = os.path.join(settings.UPLOAD_INCOMING_DIR, "bulk")
    await asyncio.to_thread(os.makedirs, bulk_dir, exist_ok=True)

    staged: list[tuple[str, str, str]] = []  # (filename, saved_path, content_hash)
    rejected = 0

    for upload in files:
        orig_name = os.path.basename(upload.filename or "resume")
        ext = os.path.splitext(orig_name)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            rejected += 1
            continue

        safe_name = f"bulk_{resolved_batch_id[:8]}_{uuid.uuid4().hex[:8]}_{orig_name}"
        saved_path = os.path.join(bulk_dir, safe_name)
        try:
            content_hash, size = await _stream_upload_and_hash(upload, saved_path)
        except OSError:
            if os.path.exists(saved_path):
                await asyncio.to_thread(os.remove, saved_path)
            rejected += 1
            continue

        if size == 0:
            if os.path.exists(saved_path):
                await asyncio.to_thread(os.remove, saved_path)
            rejected += 1
            continue

        staged.append((orig_name, saved_path, content_hash))

    # Deduplicate within this chunk first, then against existing DB hashes.
    unique_staged: list[tuple[str, str, str]] = []
    seen_in_chunk: set[str] = set()
    duplicates = 0

    for orig_name, saved_path, content_hash in staged:
        if content_hash in seen_in_chunk:
            duplicates += 1
            if os.path.exists(saved_path):
                await asyncio.to_thread(os.remove, saved_path)
            continue
        seen_in_chunk.add(content_hash)
        unique_staged.append((orig_name, saved_path, content_hash))

    existing_hashes: set[str] = set()
    if seen_in_chunk:
        rows = await db.scalars(
            select(Resume.content_hash).where(Resume.content_hash.in_(list(seen_in_chunk)))
        )
        existing_hashes = {h for h in rows.all() if h}

    now = datetime.now(timezone.utc)
    to_insert: list[Resume] = []
    for orig_name, saved_path, content_hash in unique_staged:
        if content_hash in existing_hashes:
            duplicates += 1
            if os.path.exists(saved_path):
                await asyncio.to_thread(os.remove, saved_path)
            continue
        to_insert.append(
            Resume(
                filename=orig_name[:255],
                file_path=saved_path,
                candidate_name="Pending...",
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

    batch = await db.scalar(select(UploadBatch).where(UploadBatch.batch_id == resolved_batch_id))
    if batch is None:
        batch = UploadBatch(
            batch_id=resolved_batch_id,
            total_accepted=len(to_insert),
            duplicates=duplicates,
            rejected=rejected,
            created_at=now,
        )
        db.add(batch)
    else:
        batch.total_accepted += len(to_insert)
        batch.duplicates += duplicates
        batch.rejected += rejected

    if to_insert:
        db.add_all(to_insert)

    await db.commit()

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

    if enriched.get("candidate_name"):
        resume.candidate_name = str(enriched["candidate_name"])[:255]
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

    if os.path.exists(resume.file_path):
        await asyncio.to_thread(os.remove, resume.file_path)

    await db.delete(resume)
    await db.commit()
    return {"deleted": True, "id": resume_id}
