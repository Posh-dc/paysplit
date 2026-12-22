from alembic import context
from sqlalchemy import create_engine, pool

from app import ledger_models, provider_models  # Register tables for autogenerate.
from app.config import Settings
from app.models import Base

settings = Settings()
options = {
    "target_metadata": Base.metadata,
    "include_schemas": True,
    "version_table": "paysplit_alembic_version",
}


def include_name(name, type_, parent_names):
    if type_ == "schema":
        return name == Base.metadata.schema
    return True


options["include_name"] = include_name
database_url = settings.active_database_url
if database_url is None:
    raise RuntimeError("Set the database URL for the active environment before running Alembic.")

url = database_url.get_secret_value()
if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool, hide_parameters=True)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, **options)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
