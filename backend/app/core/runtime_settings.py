from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.models import SystemSetting


@dataclass(frozen=True)
class AISettings:
    chat_model: str
    embed_model: str
    similarity_threshold: float


async def get_ai_settings(db: AsyncSession) -> AISettings:
    rows = await db.scalars(
        select(SystemSetting).where(
            SystemSetting.key.in_(
                {
                    "chat_model",
                    "embed_model",
                    "ollama_chat_model",
                    "ollama_embed_model",
                    "similarity_threshold",
                }
            )
        )
    )
    values = {row.key: row.value for row in rows.all()}

    chat_model = values.get("chat_model") or values.get("ollama_chat_model") or settings.OLLAMA_CHAT_MODEL
    embed_model = values.get("embed_model") or values.get("ollama_embed_model") or settings.OLLAMA_EMBED_MODEL
    try:
        threshold = float(values.get("similarity_threshold", "0.5"))
    except (TypeError, ValueError):
        threshold = 0.5

    return AISettings(
        chat_model=chat_model,
        embed_model=embed_model,
        similarity_threshold=min(max(threshold, 0.0), 1.0),
    )
