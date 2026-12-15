import bcrypt
from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.models import SystemSetting, User


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


async def seed_defaults():
    async with AsyncSessionLocal() as db:
        default_users = [
            ("admin", "admin123", "admin"),
            ("sales", "sales123", "sales"),
            ("authority", "auth123", "authority"),
        ]
        for username, pwd, role in default_users:
            exists = await db.scalar(select(User).where(User.username == username))
            if not exists:
                db.add(User(username=username, password_hash=hash_password(pwd), role=role))

        default_settings = {
            "ollama_chat_model": settings.OLLAMA_CHAT_MODEL,
            "ollama_embed_model": settings.OLLAMA_EMBED_MODEL,
            "watched_folder": settings.UPLOAD_INCOMING_DIR,
            "similarity_threshold": "0.5",
        }
        for key, value in default_settings.items():
            exists = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
            if not exists:
                db.add(SystemSetting(key=key, value=value))

        await db.commit()