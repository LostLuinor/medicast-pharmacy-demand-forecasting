from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    postgres_db: str = "medicast"
    postgres_user: str = "medicast"
    postgres_password: str
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    # Shared password for the synthetic seed users (local development only).
    seed_user_password: str | None = None
    dataset_dir: Path = Path(
        "../../Datasets/ProcessedDataset/dataset/indian-pharmacy-demand-and-stockout-forecasting/processed"
    )

    # ---- API ----
    session_ttl_hours: int = 12
    cookie_secure: bool = False  # set true behind HTTPS
    show_demo_accounts: bool = False  # login page lists sample accounts (never their password)
    git_sha: str | None = None
    frontend_dir: Path = Path("../frontend/build")
    # where `python -m forecast release` writes the forecast to load (scripts/load_forecast.py)
    forecast_release_dir: Path = Path("../../Forecasting/outputs/release")

    @property
    def frontend_path(self) -> Path:
        p = self.frontend_dir
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()

    @property
    def forecast_release_path(self) -> Path:
        p = self.forecast_release_dir
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def dataset_path(self) -> Path:
        p = self.dataset_dir
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()


settings = Settings()
