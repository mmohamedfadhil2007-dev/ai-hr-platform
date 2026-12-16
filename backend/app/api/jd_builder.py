
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.parser import OllamaServiceError, generate_text
from app.core.database import get_db
from app.core.runtime_settings import get_ai_settings


router = APIRouter(prefix="/api/jd", tags=["Job Description"])


class JDRequest(BaseModel):
    role_title: str
    notes: str = ""


@router.post("/generate")
async def generate_jd(request: JDRequest, db: AsyncSession = Depends(get_db)):

    prompt = f"""
    Create a professional job description for the following role.

    Role: {request.role_title}
    Additional Notes: {request.notes}

    Include these sections:
    1. Job Overview
    2. Responsibilities
    3. Required Skills
    4. Qualifications
    5. Preferred Skills

    Return a clear and well-structured job description.
    """

    ai_settings = await get_ai_settings(db)
    try:
        job_description = await generate_text(prompt, ai_settings.chat_model)
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return {
        "role_title": request.role_title,
        "jd_text": job_description,
    }
