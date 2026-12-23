import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

def engine():
    url = os.environ['DATABASE_URL'].replace('postgres://', 'postgresql://', 1)
    url = url.replace('postgresql://', 'postgresql+psycopg://', 1)
    return create_engine(url, pool_pre_ping=True)

def set_tenant(session, verified_tenant_id):
    # Invoke inside every transaction; tenant must come from authenticated membership.
    session.execute(text("SELECT set_config('app.tenant_id', :id, true)"), {'id': str(verified_tenant_id)})
