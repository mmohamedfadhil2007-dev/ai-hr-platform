
import csv
import io

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.auth import require_role
from app.models.models import SearchHistory, User


router = APIRouter(prefix="/api/reports", tags=["Reports"])


@router.get("/{search_id}/download")
async def download_report(
    search_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("admin", "sales")),
):
    result = await db.scalar(
        select(SearchHistory).where(
            SearchHistory.id == search_id,
            SearchHistory.user_id == current_user.id,
        )
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Search history not found",
        )

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Candidate Name",
        "Skills",
        "Experience Years",
        "Match Score",
        "Match Reason",
    ])

    for candidate in result.results_snapshot:
        writer.writerow([
            candidate.get("candidate_name", ""),
            ", ".join(candidate.get("skills", [])),
            candidate.get("experience_years", 0),
            candidate.get("match_score", 0),
            candidate.get("match_reason", ""),
        ])

    output.seek(0)

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=search_report_{search_id}.csv"
        },
    )
