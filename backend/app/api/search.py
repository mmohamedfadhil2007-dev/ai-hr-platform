import re
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import cast, delete, or_, select, Text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.bulk_parser import extract_experience_years, extract_skills
from app.ai.parser import OllamaServiceError, generate_embedding, generate_match_reason
from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.runtime_settings import get_ai_settings
from app.models.models import Resume, SearchHistory, User

router = APIRouter(prefix="/api/search", tags=["Search"])

# Pre-filter top candidates via pgvector HNSW index for fast 1,000+ resume search.
VECTOR_CANDIDATE_LIMIT = 60
LLM_REASON_TOP_K = 10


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


def _extract_jd_title(jd_text: str) -> str:
    for line in (jd_text or "").splitlines():
        cleaned = line.strip(" #*:-•\t")
        if 3 <= len(cleaned) <= 72:
            return cleaned
    return (jd_text or "").strip()[:60] or "Saved Job Search"


def _calibrate_semantic(cosine_distance: float) -> float:
    """Rescale nomic-embed-text cosine similarity into a readable 0–100 score.

    Raw cosine similarities for resumes typically cluster between ~0.35 (unrelated)
    and ~0.85 (very strong match). Rescaling avoids noisy/inflated percentages.
    """
    raw_sim = max(0.0, min(1.0, 1.0 - float(cosine_distance)))
    scaled = (raw_sim - 0.32) / (0.84 - 0.32)
    return max(0.0, min(1.0, scaled)) * 100.0


def _score_candidate(
    jd_text: str,
    jd_skills: list[str],
    jd_exp_required: float,
    resume: Resume,
    cosine_distance: float,
) -> dict:
    semantic_score = _calibrate_semantic(cosine_distance)

    resume_skills_raw = [str(s).strip() for s in (resume.skills or []) if str(s).strip()]
    resume_skills_lower = {s.lower(): s for s in resume_skills_raw}
    raw_lower = (resume.raw_text or "").lower()

    matched_skills: list[str] = []
    if jd_skills:
        for req in jd_skills:
            req_low = req.lower()
            if req_low in resume_skills_lower or re.search(
                rf"(?<![A-Za-z0-9]){re.escape(req)}(?![A-Za-z0-9])", raw_lower
            ):
                matched_skills.append(req)
        skill_score = (len(matched_skills) / len(jd_skills)) * 100.0
    else:
        # Keyword fallback when JD doesn't mention known skill tokens.
        jd_tokens = {w for w in re.findall(r"[a-zA-Z]{3,}", jd_text.lower()) if w not in {"the", "and", "for", "with", "that", "from", "will", "you", "our", "are", "have", "this"}}
        hits = sum(1 for tok in jd_tokens if tok in raw_lower)
        skill_score = min(100.0, (hits / max(len(jd_tokens), 1)) * 120.0) if jd_tokens else semantic_score

    cand_exp = float(resume.experience_years or 0.0)
    if jd_exp_required > 0:
        if cand_exp >= jd_exp_required:
            experience_score = 100.0
        elif cand_exp <= 0:
            experience_score = 35.0
        else:
            experience_score = max(25.0, (cand_exp / jd_exp_required) * 100.0)
    else:
        experience_score = 75.0 if cand_exp > 0 else 65.0

    weighted = 0.50 * semantic_score + 0.35 * skill_score + 0.15 * experience_score
    final_score = round(max(1.0, min(98.0, weighted)), 1)

    return {
        "match_score": final_score,
        "semantic_score": round(semantic_score, 1),
        "skill_score": round(skill_score, 1),
        "experience_score": round(experience_score, 1),
        "matched_skills": matched_skills,
    }


def _fallback_match_reason(jd_text: str, resume: Resume, matched_skills: list[str]) -> str:
    if matched_skills:
        exp_part = (
            f" with {resume.experience_years:g} yrs experience"
            if (resume.experience_years or 0) > 0
            else ""
        )
        return f"Strong match on {', '.join(matched_skills[:6])}{exp_part}."
    if resume.experience_years and resume.experience_years > 0:
        return f"Hybrid semantic match ({resume.experience_years:g} yrs experience)."
    return "Hybrid semantic match based on extracted resume text."


@router.get("/quick")
async def quick_search(
    q: str = Query(default="", min_length=0, max_length=120),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Fast global search for the topbar dropdown (candidates + saved jobs/JDs)."""
    term = q.strip()
    if not term:
        return {"candidates": [], "jobs": []}

    like_term = f"%{term}%"
    cand_rows = (
        await db.scalars(
            select(Resume)
            .where(
                or_(
                    Resume.candidate_name.ilike(like_term),
                    Resume.filename.ilike(like_term),
                    Resume.email.ilike(like_term),
                    cast(Resume.skills, Text).ilike(like_term),
                    Resume.summary.ilike(like_term),
                )
            )
            .order_by(Resume.uploaded_at.desc())
            .limit(6)
        )
    ).all()

    job_rows = (
        await db.scalars(
            select(SearchHistory)
            .where(
                SearchHistory.user_id == current_user.id,
                SearchHistory.jd_text.ilike(like_term),
            )
            .order_by(SearchHistory.created_at.desc())
            .limit(4)
        )
    ).all()

    return {
        "candidates": [
            {
                "id": r.id,
                "candidate_name": r.candidate_name or r.filename or "Unknown",
                "filename": r.filename,
                "status": r.status,
                "skills": (r.skills or [])[:4],
                "experience_years": r.experience_years or 0.0,
            }
            for r in cand_rows
        ],
        "jobs": [
            {
                "id": j.id,
                "title": _extract_jd_title(j.jd_text),
                "preview": (j.jd_text or "").strip()[:100],
                "created_at": j.created_at.isoformat() if j.created_at else None,
            }
            for j in job_rows
        ],
    }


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

    jd_skills = extract_skills(request.jd_text)
    jd_exp_required = extract_experience_years(request.jd_text)

    # 1. Fast HNSW pgvector pre-filter (scales cleanly to 1,000+ / 10,000+ resumes).
    distance = Resume.embedding.cosine_distance(jd_embedding).label("distance")
    vec_result = await db.execute(
        select(Resume, distance)
        .where(Resume.embedding.is_not(None))
        .order_by(distance)
        .limit(VECTOR_CANDIDATE_LIMIT)
    )
    rows_by_id: dict[int, tuple[Resume, float]] = {
        r.id: (r, float(d)) for r, d in vec_result.all()
    }

    # 2. Hybrid keyword boost: ensure candidates matching JD skills aren't missed.
    if jd_skills:
        skill_filters = [cast(Resume.skills, Text).ilike(f"%{s}%") for s in jd_skills[:8]]
        kw_rows = (
            await db.scalars(
                select(Resume)
                .where(Resume.embedding.is_not(None), or_(*skill_filters))
                .limit(20)
            )
        ).all()
        for r in kw_rows:
            if r.id not in rows_by_id:
                rows_by_id[r.id] = (r, 0.55)

    # 3. Calibrated weighted scoring (50% semantic + 35% skills + 15% experience).
    scored: list[tuple[Resume, dict]] = []
    min_score_pct = max(25.0, ai_settings.similarity_threshold * 75.0)
    for resume, dist_val in rows_by_id.values():
        scores = _score_candidate(request.jd_text, jd_skills, jd_exp_required, resume, dist_val)
        if scores["match_score"] >= min_score_pct or len(scores["matched_skills"]) > 0:
            scored.append((resume, scores))

    scored.sort(key=lambda pair: pair[1]["match_score"], reverse=True)
    scored = scored[:30]

    # 4. Generate LLM explanations only for the top K matches (fast & reliable at scale).
    ranked_candidates = []
    for idx, (resume, scores) in enumerate(scored):
        if idx < LLM_REASON_TOP_K:
            source_text = (resume.raw_text or "").strip() or _fallback_summary(resume)
            try:
                match_reason = await generate_match_reason(
                    request.jd_text, source_text[:4000], ai_settings.chat_model
                )
            except OllamaServiceError:
                match_reason = _fallback_match_reason(request.jd_text, resume, scores["matched_skills"])
        else:
            match_reason = _fallback_match_reason(request.jd_text, resume, scores["matched_skills"])

        ranked_candidates.append({
            "id": resume.id,
            "candidate_name": resume.candidate_name or resume.filename or "Unknown",
            "email": resume.email,
            "phone": resume.phone,
            "skills": resume.skills or [],
            "experience_years": resume.experience_years or 0.0,
            "summary": _fallback_summary(resume),
            "status": resume.status,
            "pipeline_status": resume.pipeline_status or "enriched",
            "match_score": scores["match_score"],
            "semantic_score": scores["semantic_score"],
            "skill_score": scores["skill_score"],
            "experience_score": scores["experience_score"],
            "matched_skills": scores["matched_skills"],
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
        "total_resumes": len(ranked_candidates),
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
