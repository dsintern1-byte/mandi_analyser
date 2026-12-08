from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # project root (where .env lives)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # ---- Scheduled historical collection + forecasts (off by default: needs the historical data store and a trained model) ----
    forecast_jobs_enabled: bool = False
    forecast_publish_hour_utc: int = 3        # daily: collect new days, rebuild forecasts (03:00 UTC = 08:30 IST)
    forecast_retrain_day: int = 2             # monthly: day of month for walk-forward + retrain (03:30 UTC)
    target_state: str = "Rajasthan"
    cors_origins: str = "http://localhost:8000"

    # Stage 5 (production)
    app_env: str = "development"          # "production" enables long-lived static caching
    docs_enabled: bool = True             # set DOCS_ENABLED=false to hide /docs and /redoc

    @property
    def cors_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]


settings = Settings()
