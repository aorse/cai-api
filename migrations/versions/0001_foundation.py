"""Initial CAI schemas and tenant RLS.
Revision ID: 0001_foundation
Revises:
"""
from alembic import op
import sqlalchemy as sa
from app.models import Base
revision='0001_foundation'
down_revision=None
branch_labels=None
depends_on=None
SCHEMAS=['platform','ingestion','customer_data','analytics','intelligence','operations']
TENANT_TABLES=[('platform','memberships'),('ingestion','import_batches'),('customer_data','customers'),('customer_data','transactions'),('analytics','metric_snapshots'),('intelligence','opportunities'),('operations','jobs')]
def upgrade():
    for schema in SCHEMAS:
        op.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
    Base.metadata.create_all(bind=op.get_bind(),checkfirst=True)
    for schema,table in TENANT_TABLES:
        op.create_index(f'ix_{table}_tenant',table,['tenant_id'],schema=schema)
        op.execute(sa.text(f'ALTER TABLE "{schema}"."{table}" ENABLE ROW LEVEL SECURITY'))
        op.execute(sa.text(f'ALTER TABLE "{schema}"."{table}" FORCE ROW LEVEL SECURITY'))
        op.execute(sa.text(f'''CREATE POLICY tenant_isolation ON "{schema}"."{table}"
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true),'')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true),'')::uuid)'''))
def downgrade():
    raise RuntimeError('Destructive downgrade disabled; restore verified backup')
