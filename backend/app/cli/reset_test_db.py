"""Drop and re-migrate the test database. Refuses every other database."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, text

from app.core.config import Settings
from app.core.db import make_engine

BACKEND = Path(__file__).resolve().parents[2]


def alembic_config(url: str) -> Config:
    config = Config(BACKEND / "alembic.ini")
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    config.attributes["database_url"] = url
    return config


def reset_test_database(settings: Settings) -> None:
    url = settings.database_url.get_secret_value()
    if settings.app_env != "test" or not (make_url(url).database or "").endswith("_test"):
        raise RuntimeError("Reset needs APP_ENV=test and a database name ending in _test.")
    engine = make_engine(url)
    with engine.begin() as connection:
        connection.execute(text("drop schema public cascade"))
        connection.execute(text("create schema public"))
    engine.dispose()
    command.upgrade(alembic_config(url), "head")


if __name__ == "__main__":
    reset_test_database(Settings())
