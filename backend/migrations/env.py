from alembic import context

from app.config import Settings
from app.db import make_engine

url = context.config.attributes.get("database_url") or Settings().database_url.get_secret_value()

engine = make_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
