from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.parser import OllamaServiceError, generate_embedding, generate_match_reason
from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.runtime_settings import get_ai_settings
from app.models.models import Resume, SearchHistory, User

router = APIRouter(prefix="/api/search", tags=["Search"])


class SearchRequest(BaseModel):
    jd_text: str


def _fallback_summary(resume: Resume) -> str:
    if resume.summary and resume.summary.strip():
        return resume.summary
    skills = resume.skills or []
    parts: list[str] = []
    if resume.experience_years and resume.experience_years > 0:
        parts.append(f"{resume.experience_years:g} yrs experience")
    if skills:
        parts.append(f"Skills: {', '.join(str(s) for s in skills[:8])}")
    if parts:
        return " · ".join(parts)
    return (resume.raw_text or "").strip()[:200]


def _fallback_match_reason(jd_text: str, resume: Resume) -> str:
    jd_lower = jd_text.lower()
    skills = [str(s) for s in (resume.skills or [])]
    matched = [s for s in skills if s.lower() in jd_lower]
    if matched:
        return f"Matches skills: {', '.join(matched[:6])}."
    if resume.experience_years and resume.experience_years > 0:
        return f"Semantic match based on resume text ({resume.experience_years:g} yrs experience)."
    return "Semantic match based on extracted resume text."


@router.post("")
async def search_candidates(
    request: SearchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ai_settings = await get_ai_settings(db)
    try:
        jd_embedding = await generate_embedding(request.jd_text, ai_settings.embed_model)
    except OllamaServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    distance = Resume.embedding.cosine_distance(jd_embedding).label("distance")
    result = await db.execute(
        select(Resume, distance)
        .where(Resume.embedding.is_not(None), distance <= 1 - ai_settings.similarity_threshold)
        .order_by(distance)
    )
    ranked_rows = result.all()
    ranked_candidates = []

    for resume, cosine_distance in ranked_rows:
        source_text = (resume.raw_text or "").strip() or _fallback_summary(resume)
        try:
            match_reason = await generate_match_reason(
                request.jd_text, source_text, ai_settings.chat_model
            )
        except OllamaServiceError:
            match_reason = _fallback_match_reason(request.jd_text, resume)

        ranked_candidates.append({
            "id": resume.id,
            "candidate_name": resume.candidate_name or resume.filename or "Unknown",
            "email": resume.email,
            "phone": resume.phone,
            "skills": resume.skills or [],
            "experience_years": resume.experience_years or 0.0,
            "summary": _fallback_summary(resume),
            "pipeline_status": resume.pipeline_status or "enriched",
            "match_score": round((1 - float(cosine_distance)) * 100, 2),
            "match_reason": match_reason,
        })

    search_history = SearchHistory(
        user_id=current_user.id,
        jd_text=request.jd_text,
        results_snapshot=ranked_candidates,
    )

    db.add(search_history)
    await db.commit()
    await db.refresh(search_history)

    return {
        "search_id": search_history.id,
        "total_resumes": len(ranked_rows),
        "candidates": ranked_candidates,
    }


@router.get("/history")
async def get_search_history(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.scalars(
        select(SearchHistory)
        .where(SearchHistory.user_id == current_user.id)
        .order_by(SearchHistory.created_at.desc())
    )

    history = result.all()

    return [
        {
            "id": item.id,
            "jd_text": item.jd_text,
            "results": item.results_snapshot,
            "created_at": item.created_at,
        }
        for item in history
    ]


@router.delete("/history")
async def clear_search_history(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        delete(SearchHistory).where(SearchHistory.user_id == current_user.id)
    )
    await db.commit()
    return {"deleted": result.rowcount or 0}
