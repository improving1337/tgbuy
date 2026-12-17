from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = Field(
        default="postgresql+asyncpg://localhost/store", repr=False
    )
    db_password_file: Path | None = None
    redis_url: str = "redis://localhost:6379/0"
    bot_token: SecretStr | None = None
    xrocket_token: SecretStr | None = None
    xrocket_testnet: bool = False
    admin_ids: set[int] = set()
    emoji_ids: dict[str, str] = {}

    @model_validator(mode="after")
    def compose_database(self):
        if self.db_password_file:
            password = self.db_password_file.read_text().strip()
            if not password:
                raise ValueError("Empty PostgreSQL password file")
            self.database_url = URL.create(
                "postgresql+asyncpg",
                username="store",
                password=password,
                host="db",
                port=5432,
                database="store",
            ).render_as_string(hide_password=False)
        return self


settings = Settings()
