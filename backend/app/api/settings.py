from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import require_role
from app.core.database import get_db
from app.core.seed import hash_password
from app.models.models import SystemSetting, User

router = APIRouter(tags=["Settings & Users"])


class CreateUserRequest(BaseModel):
    username: str
    password: str
    role: str  # admin | sales | authority


@router.get("/api/settings")
async def get_settings(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    rows = await db.scalars(select(SystemSetting))
    return {row.key: row.value for row in rows.all()}


@router.put("/api/settings")
async def update_settings(
    updates: dict[str, str],
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    for key, value in updates.items():
        existing = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
        if existing:
            existing.value = str(value)
        else:
            db.add(SystemSetting(key=key, value=str(value)))
    await db.commit()
    return {"updated": True, "settings": updates}


@router.get("/api/users")
async def list_users(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    users = await db.scalars(select(User).order_by(User.id))
    return [{"id": u.id, "username": u.username, "role": u.role} for u in users.all()]


@router.post("/api/users")
async def create_user(
    data: CreateUserRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    if data.role not in {"admin", "sales", "authority"}:
        raise HTTPException(status_code=400, detail="Role must be admin, sales, or authority")

    exists = await db.scalar(select(User).where(User.username == data.username))
    if exists:
        raise HTTPException(status_code=400, detail="Username already exists")

    user = User(username=data.username, password_hash=hash_password(data.password), role=data.role)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return {"id": user.id, "username": user.username, "role": user.role}
