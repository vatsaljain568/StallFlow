import threading

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.cli.reset_test_db import alembic_config, reset_test_database
from app.core.db import make_engine, make_session_factory, transaction
from app.worker import __main__ as worker
from tests.conftest import TEST_DATABASE_URL, UNREACHABLE_URL, make_settings


def alembic_head():
    return ScriptDirectory.from_config(alembic_config(TEST_DATABASE_URL)).get_current_head()


@pytest.fixture
def engine():
    engine = make_engine(TEST_DATABASE_URL)
    reset_test_database(make_settings())
    yield engine
    engine.dispose()


def test_migrations_apply_to_an_empty_database_and_repeat(engine):
    command.upgrade(alembic_config(TEST_DATABASE_URL), "head")
    with engine.connect() as connection:
        version = connection.scalar(text("select version_num from alembic_version"))
    assert version == alembic_head()


def test_transaction_commits_on_success_and_rolls_back_on_error(engine):
    sessions = make_session_factory(engine)
    with transaction(sessions) as session:
        session.execute(text("create table probe (n int)"))
        session.execute(text("insert into probe values (1)"))
    with pytest.raises(RuntimeError), transaction(sessions) as session:
        session.execute(text("insert into probe values (2)"))
        raise RuntimeError
    with engine.connect() as connection:
        assert connection.execute(text("select n from probe")).scalars().all() == [1]
    with engine.begin() as connection:
        connection.execute(text("drop table probe"))


@pytest.mark.parametrize(
    "settings",
    [
        {"database_url": "postgresql+psycopg://a:b@127.0.0.1:5432/stallflow"},
        {"app_env": "local"},
    ],
)
def test_reset_refuses_anything_but_a_test_database(settings):
    with pytest.raises(RuntimeError):
        reset_test_database(make_settings(**settings))


def test_worker_checks_the_database_and_stops():
    assert worker.run(make_settings(), threading.Event(), once=True) is True
    assert (
        worker.run(make_settings(database_url=UNREACHABLE_URL), threading.Event(), once=True)
        is False
    )
