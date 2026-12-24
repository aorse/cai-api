"""Add durable import metadata and file-level deduplication.
Revision ID: 0002_import_history
Revises: 0001_foundation
"""
from alembic import op
import sqlalchemy as sa

revision = '0002_import_history'
down_revision = '0001_foundation'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('import_batches', sa.Column('dataset_type', sa.String(30), nullable=True), schema='ingestion')
    op.add_column('import_batches', sa.Column('content_sha256', sa.String(64), nullable=True), schema='ingestion')
    op.add_column('import_batches', sa.Column('rows_received', sa.Integer(), nullable=True), schema='ingestion')
    op.add_column('import_batches', sa.Column('rows_inserted', sa.Integer(), nullable=True), schema='ingestion')
    op.add_column('import_batches', sa.Column('rows_skipped', sa.Integer(), nullable=True), schema='ingestion')
    op.add_column('import_batches', sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')), schema='ingestion')
    op.create_index('uq_import_completed_file', 'import_batches', ['tenant_id', 'dataset_type', 'content_sha256'],
        unique=True, schema='ingestion', postgresql_where=sa.text("status = 'COMPLETED' AND content_sha256 IS NOT NULL"))
    op.create_index('ix_import_batches_tenant_created', 'import_batches', ['tenant_id', 'created_at'], schema='ingestion')

def downgrade():
    raise RuntimeError('Destructive downgrade disabled; restore verified backup')
