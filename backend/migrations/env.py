from alembic import context

from app.core.config import Settings
from app.core.db import make_engine
from app.models import Base

url = context.config.attributes.get("database_url") or Settings().database_url.get_secret_value()

engine = make_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
