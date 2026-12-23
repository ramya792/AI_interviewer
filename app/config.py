from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    GROQ_API_KEY: str = ""
    GROQ_CHAT_MODEL: str = "openai/gpt-oss-20b"
    GROQ_EVALUATION_MODEL: str = "openai/gpt-oss-20b"
    BEY_API_KEY: str = ""
    BEY_AVATAR_ID: str = ""
    APP_SESSION_SECRET: str = "development-only-change-this-secret"
    DATABASE_URL: str = "sqlite:///./interviews.db"
    MAX_PDF_SIZE_MB: int = 5
    INTERVIEW_QUESTION_LIMIT: int = 8
    MAX_VIDEO_MINUTES: int = 10
    SESSION_RETENTION_HOURS: int = 24


@lru_cache
def get_settings() -> Settings:
    return Settings()
