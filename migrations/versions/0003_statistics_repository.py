"""Add complete, immutable customer analytics/RFM snapshots without changing foundation metric_snapshots."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0003_statistics_repository'
down_revision = '0002_import_history'
branch_labels = None
depends_on = None


def upgrade():
    # analytics schema and analytics.metric_snapshots already exist since 0001_foundation.
    op.create_table(
        'customer_analytics_snapshots',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('scope', sa.String(20), nullable=False),
        sa.Column('as_of_date', sa.Date(), nullable=False),
        sa.Column('algorithm_version', sa.String(30), nullable=False),
        sa.Column('source_fingerprint', sa.String(64), nullable=False),
        sa.Column('metrics', postgresql.JSONB(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='COMPLETED'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.ForeignKeyConstraint(['tenant_id'], ['platform.tenants.id'], name='fk_cas_tenant'),
        sa.CheckConstraint("scope IN ('all', 'test')", name='ck_cas_scope'),
        sa.CheckConstraint("status = 'COMPLETED'", name='ck_cas_status'),
        sa.CheckConstraint("source_fingerprint ~ '^[0-9a-f]{64}$'", name='ck_cas_fingerprint'),
        sa.CheckConstraint("jsonb_typeof(metrics) = 'object'", name='ck_cas_metrics'),
        sa.UniqueConstraint('tenant_id', 'scope', 'as_of_date', 'algorithm_version', 'source_fingerprint', name='uq_cas_identity'),
        sa.UniqueConstraint('id', 'tenant_id', name='uq_cas_id_tenant'),
        schema='analytics',
    )
    op.create_index('ix_cas_tenant_date', 'customer_analytics_snapshots', ['tenant_id', 'as_of_date', 'created_at'], schema='analytics')
    op.create_table(
        'customer_rfm_snapshots',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('snapshot_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('customer_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('recency_days', sa.Integer(), nullable=True),
        sa.Column('frequency', sa.Integer(), nullable=False),
        sa.Column('monetary', sa.Numeric(18, 2), nullable=False),
        sa.Column('r_score', sa.SmallInteger(), nullable=True),
        sa.Column('f_score', sa.SmallInteger(), nullable=True),
        sa.Column('m_score', sa.SmallInteger(), nullable=True),
        sa.Column('rfm_code', sa.String(3), nullable=True),
        sa.ForeignKeyConstraint(['snapshot_id', 'tenant_id'], ['analytics.customer_analytics_snapshots.id', 'analytics.customer_analytics_snapshots.tenant_id'], name='fk_crs_snapshot_tenant'),
        sa.ForeignKeyConstraint(['customer_id', 'tenant_id'], ['customer_data.customers.id', 'customer_data.customers.tenant_id'], name='fk_crs_customer_tenant'),
        sa.UniqueConstraint('snapshot_id', 'customer_id', name='uq_crs_snapshot_customer'),
        sa.CheckConstraint('frequency >= 0', name='ck_crs_frequency'),
        sa.CheckConstraint('monetary >= 0', name='ck_crs_monetary'),
        sa.CheckConstraint('recency_days IS NULL OR recency_days >= 0', name='ck_crs_recency'),
        sa.CheckConstraint("(frequency = 0 AND monetary = 0 AND recency_days IS NULL AND r_score IS NULL AND f_score IS NULL AND m_score IS NULL AND rfm_code IS NULL) OR (frequency > 0 AND recency_days IS NOT NULL AND r_score BETWEEN 1 AND 5 AND f_score BETWEEN 1 AND 5 AND m_score BETWEEN 1 AND 5 AND rfm_code = (r_score::text || f_score::text || m_score::text))", name='ck_crs_consistency'),
        schema='analytics',
    )
    op.create_index('ix_crs_tenant_snapshot', 'customer_rfm_snapshots', ['tenant_id', 'snapshot_id'], schema='analytics')
    for table in ('customer_analytics_snapshots', 'customer_rfm_snapshots'):
        op.execute(f'ALTER TABLE analytics.{table} ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE analytics.{table} FORCE ROW LEVEL SECURITY')
        op.execute(f"CREATE POLICY {table}_select ON analytics.{table} FOR SELECT TO cai_runtime USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)")
        op.execute(f"CREATE POLICY {table}_insert ON analytics.{table} FOR INSERT TO cai_runtime WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)")
    op.execute('GRANT USAGE ON SCHEMA analytics TO cai_runtime')
    op.execute('GRANT SELECT, INSERT ON analytics.customer_analytics_snapshots, analytics.customer_rfm_snapshots TO cai_runtime')


def downgrade():
    # Destructive only for C1 snapshots; foundation metric_snapshots is untouched.
    op.execute('REVOKE SELECT, INSERT ON analytics.customer_analytics_snapshots, analytics.customer_rfm_snapshots FROM cai_runtime')
    op.drop_index('ix_crs_tenant_snapshot', table_name='customer_rfm_snapshots', schema='analytics')
    op.drop_table('customer_rfm_snapshots', schema='analytics')
    op.drop_index('ix_cas_tenant_date', table_name='customer_analytics_snapshots', schema='analytics')
    op.drop_table('customer_analytics_snapshots', schema='analytics')
