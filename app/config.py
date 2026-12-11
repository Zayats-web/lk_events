from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = "sqlite:///./lk_mvp.db"
    secret_key: str = "change-me"
    session_days: int = 7
    base_url: str = "http://localhost:8000"
    # Показывать ли на форме входа демонстрационные доступы. Для локальной
    # защиты удобно, для любой публикации — выключить (DEMO_MODE=0).
    demo_mode: bool = True

    @property
    def allowed_origins(self) -> set[str]:
        """Откуда форме разрешено приходить. Локальный запуск — три адреса."""
        base = self.base_url.rstrip("/")
        return {
            base,
            "http://localhost:8000",
            "http://127.0.0.1:8000",
            "http://testserver",
        }

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")


settings = Settings()