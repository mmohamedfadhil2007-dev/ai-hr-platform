from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Query
from sqlalchemy import cast, func, or_, select, Text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.models import Resume, SearchHistory, User

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


def _period_cutoff(period: str | None) -> datetime | None:
    now = datetime.now(timezone.utc)
    if period == "this_month":
        return datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    if period == "last_30_days":
        return now - timedelta(days=30)
    if period == "this_quarter":
        q_month = ((now.month - 1) // 3) * 3 + 1
        return datetime(now.year, q_month, 1, tzinfo=timezone.utc)
    return None


def _extract_jd_label(jd_text: str) -> str:
    for line in (jd_text or "").splitlines():
        cleaned = line.strip(" #*:-•\t")
        if 3 <= len(cleaned) <= 72:
            return cleaned
    return (jd_text or "").strip()[:60] or "Untitled Role"


@router.get("/roles")
async def get_dashboard_roles(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Return dynamic role/skill filter options derived from live PostgreSQL records."""
    resumes = (await db.scalars(select(Resume.skills))).all()
    skill_counts: dict[str, int] = {}
    for skill_list in resumes:
        if not isinstance(skill_list, list):
            continue
        seen = set()
        for raw in skill_list:
            skill = str(raw).strip()
            if not skill:
                continue
            key = skill.lower()
            if key in seen:
                continue
            seen.add(key)
            skill_counts[skill] = skill_counts.get(skill, 0) + 1

    # Top skills appearing on resumes act as clean role/skill tracks.
    top_skills = sorted(skill_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:12]
    roles = [{"value": s, "label": s, "count": cnt, "kind": "skill"} for s, cnt in top_skills]

    # Also include distinct JD titles from search history if they aren't already listed.
    jd_rows = (
        await db.scalars(select(SearchHistory.jd_text).order_by(SearchHistory.created_at.desc()).limit(20))
    ).all()
    seen_labels = {r["label"].lower() for r in roles}
    for jd in jd_rows:
        label = _extract_jd_label(jd)
        if label.lower() in seen_labels or len(roles) >= 18:
            continue
        seen_labels.add(label.lower())
        roles.append({"value": label, "label": label, "count": 0, "kind": "jd"})

    return {"roles": roles}


@router.get("/stats")
async def get_dashboard_stats(
    role: str | None = Query(default=None),
    period: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = select(Resume.status, func.count(Resume.id))

    cutoff = _period_cutoff(period)
    if cutoff is not None:
        query = query.where(Resume.uploaded_at >= cutoff)

    if role and role.strip() and role.strip().lower() != "all roles":
        term = f"%{role.strip()}%"
        query = query.where(
            or_(
                cast(Resume.skills, Text).ilike(term),
                Resume.raw_text.ilike(term),
                Resume.summary.ilike(term),
            )
        )

    rows = await db.execute(query.group_by(Resume.status))
    counts = {row[0]: int(row[1]) for row in rows.all()}

    new_count = counts.get("new", 0)
    shortlisted = counts.get("shortlisted", 0)
    selected = counts.get("selected", 0)
    rejected = counts.get("rejected", 0)

    return {
        "total": new_count + shortlisted + selected + rejected,
        "new": new_count,
        "shortlisted": shortlisted,
        "selected": selected,
        "rejected": rejected,
    }
