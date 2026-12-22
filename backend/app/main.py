import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.database import init_db
from app.core.seed import seed_defaults
from app.watcher.resume_watcher import start_watcher
from app.worker.pipeline_worker import start_pipeline_worker, stop_pipeline_worker
from app.api import auth, dashboard, resumes, settings as settings_api, search
from app.api import jd_builder
from app.api import reports
from app.api import admin


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(settings.UPLOAD_INCOMING_DIR, exist_ok=True)
    os.makedirs(settings.UPLOAD_PROCESSED_DIR, exist_ok=True)

    await init_db()
    await seed_defaults()

    observer = start_watcher()
    start_pipeline_worker()

    try:
        yield
    finally:
        await stop_pipeline_worker()
        observer.stop()
        observer.join()


app = FastAPI(title="AI HR Platform API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(resumes.router)
app.include_router(dashboard.router)
app.include_router(settings_api.router)
app.include_router(search.router)
app.include_router(jd_builder.router)
app.include_router(reports.router)
app.include_router(admin.router)


@app.get("/health")
async def health_check():
    return {"status": "ok"}
