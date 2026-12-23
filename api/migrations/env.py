"""Run by app.db.engine when the API starts, with an open connection."""
from alembic import context

from app.db.models import Base

context.configure(connection=context.config.attributes["connection"],
                  target_metadata=Base.metadata, render_as_batch=True)
with context.begin_transaction():
    context.run_migrations()
