from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    pool_size=30,
    max_overflow=50,
    pool_timeout=60,
    pool_pre_ping=True,
    pool_recycle=1800,
)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


async def _migrate_resumes_table(conn) -> None:
    """Safely add bulk pipeline columns and indexes without wiping existing data."""
    statements = [
        "ALTER TABLE resumes ADD COLUMN IF NOT EXISTS content_hash VARCHAR(64)",
        "ALTER TABLE resumes ADD COLUMN IF NOT EXISTS batch_id VARCHAR(64)",
        "ALTER TABLE resumes ADD COLUMN IF NOT EXISTS pipeline_status VARCHAR(20) NOT NULL DEFAULT 'enriched'",
        "ALTER TABLE resumes ADD COLUMN IF NOT EXISTS pipeline_error TEXT",
        "ALTER TABLE resumes ADD COLUMN IF NOT EXISTS email VARCHAR(255)",
        "ALTER TABLE resumes ADD COLUMN IF NOT EXISTS phone VARCHAR(64)",
        "ALTER TABLE resumes ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW()",
        "CREATE INDEX IF NOT EXISTS ix_resumes_content_hash ON resumes (content_hash)",
        "CREATE INDEX IF NOT EXISTS ix_resumes_batch_id ON resumes (batch_id)",
        "CREATE INDEX IF NOT EXISTS ix_resumes_pipeline_status ON resumes (pipeline_status)",
        "CREATE INDEX IF NOT EXISTS ix_resumes_embedding_hnsw ON resumes USING hnsw (embedding vector_cosine_ops)",
        "CREATE INDEX IF NOT EXISTS ix_resumes_skills_gin ON resumes USING gin (skills)",
    ]
    for stmt in statements:
        await conn.execute(text(stmt))


async def init_db():
    from app.models import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        await _migrate_resumes_table(conn)
