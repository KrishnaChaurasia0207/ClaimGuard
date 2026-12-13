"""
ClaimGuard — centralised application settings.
All values are loaded from environment variables / .env file.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_embedding_model: str = "gemini-embedding-001"

    # Database
    database_url: str = "sqlite:///./claimguard.db"

    # Coverage analysis
    confidence_threshold: float = 0.75  # below this → human review flag

    # App
    backend_url: str = "http://localhost:8000"


settings = Settings()
