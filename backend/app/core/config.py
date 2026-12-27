from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Scheduler Agentic AI"
    database_url: str = "postgresql+psycopg://scheduler_admin:change_me@localhost:5432/scheduler_db"
    webhook_secret: str = "change-this-webhook-secret"
    cors_origins: str = "http://localhost:5173"
    output_dir: str = "./output"
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

settings = Settings()
