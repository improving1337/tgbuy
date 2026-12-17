from shop.config import Settings
from shop.db import Store
from shop.seed import seed


def test_single_token_setup(tmp_path, monkeypatch):
    for key in ("ADMIN_IDS", "BOT_TOKEN", "DB_PASSWORD_FILE", "DATABASE_URL"):
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / ".env"
    env.write_text("BOT_TOKEN=123456:example\n")
    secret = tmp_path / "password"
    secret.write_text("test-only-password")
    config = Settings(_env_file=env, db_password_file=secret)
    assert config.bot_token.get_secret_value() == "123456:example"
    assert config.admin_ids == set()
    assert config.database_url.endswith("@db:5432/store")
    assert "test-only-password" not in repr(config)
    db = Store()
    seed(db)
    assert db.cfg["rocket"] is True
    db.cfg["rocket"] = False
    seed(db)
    assert db.cfg["rocket"] is False
