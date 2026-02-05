"""Load configuration from environment. Fails fast if required keys are missing."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    OPENAI_API_KEY: str
    RESUME_DOC_ID: str
    GOOGLE_APPLICATION_CREDENTIALS: str

    # Optional
    FIRECRAWL_API_KEY: str | None = None
    # Optional: folder ID where the resume copy is created (share this folder with the service account;
    # copy then uses that Drive's quota instead of the service account's limited storage)
    GOOGLE_DRIVE_COPY_FOLDER_ID: str | None = None
    # Optional: path to a text file listing additional skills (bullet points with "-"). Used by the personal manager agent.
    ADDITIONAL_SKILLS_PATH: str | None = None

    # Optional tuning
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_TIMEOUT_SECONDS: int = 60
    OPENAI_MAX_RETRIES: int = 3
    SCRAPE_TIMEOUT_SECONDS: int = 30


def get_config() -> Settings:
    """Return validated settings. Raises if required env vars are missing."""
    return Settings()
