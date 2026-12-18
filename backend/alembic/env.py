from alembic import context
from sqlalchemy import create_engine

from app.core.config import settings
from app.core.models import Base

# Migração conecta como DONO do schema (MIGRATE_DATABASE_URL); o app conecta como os_app (DATABASE_URL), sujeito ao RLS.
engine = create_engine(settings.migrate_database_url or settings.database_url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
