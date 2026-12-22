from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", env_file_encoding="utf-8-sig", extra="ignore"
    )
    database_url: str = Field(
        default=f"sqlite+aiosqlite:///{(ROOT / 'store.sqlite3').as_posix()}", repr=False
    )
    db_password_file: Path | None = None
    redis_url: str | None = None
    bot_token: SecretStr | None = None
    cryptobot_token: SecretStr | None = None
    xrocket_token: SecretStr | None = None
    banka_api_key: SecretStr | None = None
    wallet_address: str = ""
    toncenter_api_key: SecretStr | None = None
    tonapi_key: SecretStr | None = None
    payout_card_key: SecretStr | None = None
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
