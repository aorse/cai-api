"""Initial CAI schemas, tables and tenant RLS.

Revision ID: 0001_foundation
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

revision = '0001_foundation'
down_revision = None
branch_labels = None
depends_on = None

SCHEMAS = ('platform', 'ingestion', 'customer_data', 'analytics', 'intelligence', 'operations')
TENANT_TABLES = (
    ('platform', 'memberships'), ('ingestion', 'import_batches'),
    ('customer_data', 'customers'), ('customer_data', 'transactions'),
    ('analytics', 'metric_snapshots'), ('intelligence', 'opportunities'),
    ('operations', 'jobs'),
)

def uid():
    return sa.Column('id', UUID(as_uuid=True), primary_key=True)

def tenant():
    return sa.Column('tenant_id', UUID(as_uuid=True), sa.ForeignKey('platform.tenants.id'), nullable=False)

def upgrade():
    for schema in SCHEMAS:
        op.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
    op.create_table('tenants', uid(), sa.Column('name', sa.String(200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='platform')
    op.create_table('memberships', uid(), tenant(),
        sa.Column('external_user_id', sa.String(200), nullable=False),
        sa.Column('role', sa.String(30), nullable=False),
        sa.UniqueConstraint('tenant_id', 'external_user_id'), schema='platform')
    op.create_table('customers', uid(), tenant(),
        sa.Column('customer_key', sa.String(200), nullable=False),
        sa.Column('attributes', JSONB, nullable=False),
        sa.UniqueConstraint('tenant_id', 'customer_key'),
        sa.UniqueConstraint('tenant_id', 'id', name='uq_customer_tenant_id'), schema='customer_data')
    op.create_table('transactions', uid(), tenant(),
        sa.Column('customer_id', UUID(as_uuid=True), nullable=False),
        sa.Column('source_transaction_id', sa.String(200), nullable=False),
        sa.Column('transaction_date', sa.Date(), nullable=False),
        sa.Column('amount', sa.Numeric(16, 2), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id', 'customer_id'],
            ['customer_data.customers.tenant_id', 'customer_data.customers.id']),
        sa.UniqueConstraint('tenant_id', 'source_transaction_id'), schema='customer_data')
    op.create_table('import_batches', uid(), tenant(),
        sa.Column('filename', sa.String(255), nullable=False),
        sa.Column('status', sa.String(30), nullable=False), schema='ingestion')
    op.create_table('metric_snapshots', uid(), tenant(),
        sa.Column('dataset_version', sa.Integer(), nullable=False),
        sa.Column('metrics', JSONB, nullable=False), schema='analytics')
    op.create_table('opportunities', uid(), tenant(),
        sa.Column('title', sa.String(250), nullable=False),
        sa.Column('evidence', JSONB, nullable=False), schema='intelligence')
    op.create_table('jobs', uid(), tenant(),
        sa.Column('kind', sa.String(50), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('payload', JSONB, nullable=False), schema='operations')
    for schema, table in TENANT_TABLES:
        op.create_index(f'ix_{table}_tenant', table, ['tenant_id'], schema=schema)
        op.execute(sa.text(f'ALTER TABLE "{schema}"."{table}" ENABLE ROW LEVEL SECURITY'))
        op.execute(sa.text(f'ALTER TABLE "{schema}"."{table}" FORCE ROW LEVEL SECURITY'))
        op.execute(sa.text(f'''CREATE POLICY tenant_isolation ON "{schema}"."{table}"
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)'''))

def downgrade():
    raise RuntimeError('Destructive downgrade disabled; restore verified backup')

