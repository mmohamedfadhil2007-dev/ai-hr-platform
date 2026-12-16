from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://aihr_user:aihr_password@localhost:5432/aihr_db"
    JWT_SECRET_KEY: str = "aihr-prototype-secret-key-2026-change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    UPLOAD_INCOMING_DIR: str = "../uploads/incoming"
    UPLOAD_PROCESSED_DIR: str = "../uploads/processed"

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_CHAT_MODEL: str = "llama3.2:3b"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
