from alembic import context

from saturn.db.models import Base
from saturn.db.session import engine


def is_ours(obj, name, type_, reflected, compare_to):
    # The job queue creates and upgrades its own tables.
    return not (type_ == "table" and name.startswith("procrastinate_"))


with engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, include_object=is_ours)
    with context.begin_transaction():
        context.run_migrations()
