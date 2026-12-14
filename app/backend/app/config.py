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
        "../../ProcessedDataset/dataset/indian-pharmacy-demand-and-stockout-forecasting/processed"
    )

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
