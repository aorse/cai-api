import os
from alembic import context
from sqlalchemy import create_engine, pool
from app.models import Base
url=os.environ['DATABASE_URL'].replace('postgres://','postgresql://',1).replace('postgresql://','postgresql+psycopg://',1)
with create_engine(url,poolclass=pool.NullPool).connect() as connection:
    context.configure(connection=connection,target_metadata=Base.metadata,include_schemas=True)
    with context.begin_transaction():
        context.run_migrations()
