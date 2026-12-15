import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, dashboard, resumes, settings as settings_api
from app.core.config import settings
from app.core.database import init_db
from app.core.seed import seed_defaults


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(settings.UPLOAD_INCOMING_DIR, exist_ok=True)
    os.makedirs(settings.UPLOAD_PROCESSED_DIR, exist_ok=True)
    await init_db()
    await seed_defaults()
    yield


app = FastAPI(title="AI HR Platform API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(resumes.router)
app.include_router(dashboard.router)
app.include_router(settings_api.router)


@app.get("/health")
async def health_check():
    return {"status": "ok"}