from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.models import Resume, User

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get("/stats")
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rows = await db.execute(select(Resume.status, func.count(Resume.id)).group_by(Resume.status))
    counts = {row[0]: row[1] for row in rows.all()}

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