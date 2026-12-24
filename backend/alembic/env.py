from sqlalchemy import create_engine

from aitp.config import get_settings
from aitp.models import SCHEMAS, metadata
from alembic import context

engine = create_engine(get_settings().owner_database_url)
with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=metadata,
        include_schemas=True,
        include_name=lambda name, kind, _: name in SCHEMAS if kind == "schema" else True,
        version_table_schema="public",
    )
    with context.begin_transaction():
        context.run_migrations()
