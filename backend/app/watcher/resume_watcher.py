
import os
import shutil
import asyncio
import logging
import threading
import uuid

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from app.ai.parser import OllamaServiceError, process_resume
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.runtime_settings import get_ai_settings
from app.models.models import Resume

logger = logging.getLogger(__name__)


class ResumeHandler(FileSystemEventHandler):

    def __init__(self, loop):
        self.loop = loop
        self.pending_files: set[str] = set()
        self.pending_lock = threading.Lock()
        super().__init__()

    def on_created(self, event):
        if event.is_directory:
            return

        if os.path.basename(event.src_path).startswith("bulk_"):
            return

        extension = os.path.splitext(event.src_path)[1].lower()

        if extension not in {".pdf", ".docx"}:
            return

        with self.pending_lock:
            if event.src_path in self.pending_files:
                return
            self.pending_files.add(event.src_path)

        future = asyncio.run_coroutine_threadsafe(self.process_file(event.src_path), self.loop)
        future.add_done_callback(lambda _: self._clear_pending(event.src_path))

    def _clear_pending(self, file_path: str) -> None:
        with self.pending_lock:
            self.pending_files.discard(file_path)

    async def _wait_for_file_ready(self, file_path: str) -> bool:
        previous_size = -1
        for _ in range(3):
            await asyncio.sleep(1)
            try:
                stat = await asyncio.to_thread(os.stat, file_path)
            except OSError:
                return False
            if stat.st_size > 0 and stat.st_size == previous_size:
                return True
            previous_size = stat.st_size
        return False

    async def process_file(self, file_path: str):
        if not await self._wait_for_file_ready(file_path):
            logger.warning("Watched resume was not ready for processing: %s", file_path)
            return

        try:
            async with AsyncSessionLocal() as db:
                ai_settings = await get_ai_settings(db)
                parsed_data = await process_resume(
                    file_path, ai_settings.chat_model, ai_settings.embed_model
                )
                filename = os.path.basename(file_path)
                resume = Resume(
                    filename=filename,
                    file_path=file_path,
                    candidate_name=parsed_data["candidate_name"],
                    raw_text=parsed_data["raw_text"],
                    skills=parsed_data["skills"],
                    experience_years=parsed_data["experience_years"],
                    summary=parsed_data["summary"],
                    embedding=parsed_data["embedding"],
                    status="new",
                )
                db.add(resume)
                await db.commit()

                os.makedirs(settings.UPLOAD_PROCESSED_DIR, exist_ok=True)
                processed_path = os.path.join(
                    settings.UPLOAD_PROCESSED_DIR,
                    f"{uuid.uuid4().hex[:8]}_{filename}",
                )
                await asyncio.to_thread(shutil.move, file_path, processed_path)
                resume.file_path = processed_path
                await db.commit()
                logger.info("Watched resume saved: %s", filename)
        except OllamaServiceError as exc:
            logger.warning("Unable to process watched resume %s: %s", file_path, exc.detail)
        except Exception:
            logger.exception("Unexpected error while processing watched resume %s", file_path)


def start_watcher():
    incoming_dir = settings.UPLOAD_INCOMING_DIR

    os.makedirs(incoming_dir, exist_ok=True)

    loop = asyncio.get_running_loop()
    event_handler = ResumeHandler(loop)

    observer = Observer()
    observer.schedule(
        event_handler,
        incoming_dir,
        recursive=False,
    )

    observer.start()

    print(f"Watching folder: {incoming_dir}")

    return observer
