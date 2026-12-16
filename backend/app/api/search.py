
import math

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.auth import get_current_user
from app.models.models import Resume, SearchHistory, User
from app.ai.parser import generate_embedding, generate_match_reason


router = APIRouter(prefix="/api/search", tags=["Search"])


class SearchRequest(BaseModel):
    jd_text: str


def cosine_similarity(vector1, vector2):
    dot_product = sum(a * b for a, b in zip(vector1, vector2))

    magnitude1 = math.sqrt(sum(a * a for a in vector1))
    magnitude2 = math.sqrt(sum(b * b for b in vector2))

    if magnitude1 == 0 or magnitude2 == 0:
        return 0.0

    return dot_product / (magnitude1 * magnitude2)


@router.post("")
async def search_candidates(
    request: SearchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    jd_embedding = generate_embedding(request.jd_text)

    result = await db.scalars(
        select(Resume).where(Resume.embedding.is_not(None))
    )

    resumes = result.all()
    ranked_candidates = []

    for resume in resumes:
        score = cosine_similarity(jd_embedding, resume.embedding)

        match_reason = generate_match_reason(
            request.jd_text,
            resume.raw_text
        )

        ranked_candidates.append({
            "id": resume.id,
            "candidate_name": resume.candidate_name,
            "skills": resume.skills,
            "experience_years": resume.experience_years,
            "summary": resume.summary,
            "match_score": round(score * 100, 2),
            "match_reason": match_reason,
        })

    ranked_candidates.sort(
        key=lambda candidate: candidate["match_score"],
        reverse=True
    )

    search_history = SearchHistory(
        user_id=current_user.id,
        jd_text=request.jd_text,
        results_snapshot=ranked_candidates,
    )

    db.add(search_history)
    await db.commit()
    await db.refresh(search_history)

    return {
        "total_resumes": len(resumes),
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
