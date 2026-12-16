
import httpx

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings


router = APIRouter(prefix="/api/jd", tags=["Job Description"])


class JDRequest(BaseModel):
    role_title: str
    notes: str = ""


@router.post("/generate")
async def generate_jd(request: JDRequest):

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

    response = httpx.post(
        f"{settings.OLLAMA_BASE_URL}/api/generate",
        json={
            "model": settings.OLLAMA_CHAT_MODEL,
            "prompt": prompt,
            "stream": False,
        },
        timeout=300,
    )

    response.raise_for_status()

    return {
        "role_title": request.role_title,
        "job_description": response.json()["response"].strip(),
    }
