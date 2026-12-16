
import os
import shutil
import asyncio

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from app.ai.parser import process_resume
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.models import Resume

class ResumeHandler(FileSystemEventHandler):

    def __init__(self, loop):
        self.loop = loop
        super().__init__()

    def on_created(self, event):
        if event.is_directory:
            return

        extension = os.path.splitext(event.src_path)[1].lower()

        if extension not in {".pdf", ".docx"}:
            return

        asyncio.run_coroutine_threadsafe(
            self.process_file(event.src_path),
            self.loop
        )
    async def process_file(self, file_path: str):
        print(f"New resume detected: {file_path}")

        parsed_data = process_resume(file_path)

        os.makedirs(settings.UPLOAD_PROCESSED_DIR, exist_ok=True)

        filename = os.path.basename(file_path)
        processed_path = os.path.join(
            settings.UPLOAD_PROCESSED_DIR, filename
        )

        shutil.move(file_path, processed_path)

        async with AsyncSessionLocal() as db:
            resume = Resume(
                filename=filename,
                file_path=processed_path,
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

        print("Resume saved to database!")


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
