from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Any Postgres with pgvector. Hosts hand out "postgres://" or
    # "postgresql://" URLs; `dsn` adds the driver SQLAlchemy needs.
    database_url: str

    google_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"
    embedding_dim: int = 3072

    # Listings enriched per scheduler tick. Each costs one LLM request, so this
    # times the ticks per day must stay under the Gemini daily quota.
    enrich_per_tick: int = 5

    telegram_bot_token: str = ""

    # Scheduler that calls /jobs/tick. Only the release step uses it.
    qstash_url: str = "https://qstash.upstash.io"
    qstash_token: str = ""

    # Shared secrets. Every endpoint they protect refuses all calls while unset.
    telegram_webhook_secret: str = ""
    cron_secret: str = ""
    admin_token: str = ""

    @property
    def dsn(self) -> str:
        _, _, rest = self.database_url.partition("://")
        return f"postgresql+psycopg://{rest}"


settings = Settings()  # type: ignore[call-arg]
