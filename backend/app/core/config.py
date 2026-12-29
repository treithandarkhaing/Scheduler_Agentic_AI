import os

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Scheduler Agentic AI"
    database_url: str = "postgresql+psycopg://scheduler_admin:change_me@localhost:5432/scheduler_db"
    webhook_secret: str = "change-this-webhook-secret"
    cors_origins: str = "http://localhost:5173"
    output_dir: str = "/tmp/scheduler_output" if os.getenv("VERCEL") else "./output"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    jwt_secret: str = "change-this-jwt-secret-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        if isinstance(value, str):
            if value.startswith("postgres://"):
                return "postgresql+psycopg://" + value[len("postgres://"):]
            if value.startswith("postgresql://"):
                return "postgresql+psycopg://" + value[len("postgresql://"):]
        return value


settings = Settings()
