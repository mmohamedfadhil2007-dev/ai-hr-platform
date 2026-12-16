import os
import asyncio
import uuid
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_role
from app.core.config import settings
from app.core.database import get_db
from app.core.runtime_settings import get_ai_settings
from app.models.models import Resume, User
from app.ai.parser import OllamaServiceError, process_resume

router = APIRouter(prefix="/api/resumes", tags=["Resumes"])

ALLOWED_EXTENSIONS = {".pdf", ".docx"}


class StatusUpdate(BaseModel):
    status: str  # new | shortlisted | selected | rejected


def serialize_resume(r: Resume) -> dict:
    return {
        "id": r.id,
        "filename": r.filename,
        "candidate_name": r.candidate_name,
        "skills": r.skills or [],
        "experience_years": r.experience_years,
        "summary": r.summary,
        "status": r.status,
        "uploaded_at": r.uploaded_at.isoformat() if r.uploaded_at else None,
    }


def _write_file(path: str, content: bytes) -> None:
    with open(path, "wb") as buffer:
        buffer.write(content)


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
    )

    db.add(resume)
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
