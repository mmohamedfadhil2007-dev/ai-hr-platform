from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import require_role
from app.core.database import get_db
from app.core.seed import hash_password
from app.models.models import User


router = APIRouter(prefix="/api/admin", tags=["Administration"])
VALID_ROLES = {"admin", "sales", "authority"}


class AdminUserCreate(BaseModel):
    username: str
    password: str
    role: str


class RoleUpdate(BaseModel):
    role: str


def serialize_user(user: User) -> dict:
    return {"id": user.id, "username": user.username, "role": user.role, "active": True}


@router.get("/users")
async def list_admin_users(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    users = await db.scalars(select(User).order_by(User.id))
    return [serialize_user(user) for user in users.all()]


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_admin_user(
    data: AdminUserCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    if data.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Role must be admin, sales, or authority")
    if await db.scalar(select(User).where(User.username == data.username)):
        raise HTTPException(status_code=400, detail="Username already exists")
    user = User(username=data.username, password_hash=hash_password(data.password), role=data.role)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return serialize_user(user)


@router.patch("/users/{user_id}")
async def update_admin_user_role(
    user_id: int,
    data: RoleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
):
    if data.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Role must be admin, sales, or authority")
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot change your own role")
    user = await db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.role = data.role
    await db.commit()
    await db.refresh(user)
    return serialize_user(user)


@router.delete("/users/{user_id}")
async def delete_admin_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
):
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    user = await db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    await db.delete(user)
    await db.commit()
    return {"deleted": True, "id": user_id}
