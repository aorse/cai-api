import uuid
from sqlalchemy import Column, String, Date, DateTime, Numeric, Integer, ForeignKey, ForeignKeyConstraint, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import declarative_base
Base = declarative_base()

def idcol():
    return Column('id', UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
def tenantcol():
    return Column('tenant_id', UUID(as_uuid=True), ForeignKey('platform.tenants.id'), nullable=False)

class Tenant(Base):
    __tablename__='tenants'; __table_args__={'schema':'platform'}
    id=idcol(); name=Column(String(200),nullable=False)
    created_at=Column(DateTime(timezone=True),server_default=func.now(),nullable=False)
class Membership(Base):
    __tablename__='memberships'; __table_args__=(UniqueConstraint('tenant_id','external_user_id'),{'schema':'platform'})
    id=idcol(); tenant_id=tenantcol(); external_user_id=Column(String(200),nullable=False); role=Column(String(30),nullable=False)
class Customer(Base):
    __tablename__='customers'; __table_args__=(UniqueConstraint('tenant_id','customer_key'),UniqueConstraint('tenant_id','id',name='uq_customer_tenant_id'),{'schema':'customer_data'})
    id=idcol(); tenant_id=tenantcol(); customer_key=Column(String(200),nullable=False); attributes=Column(JSONB,nullable=False,default=dict)
class Transaction(Base):
    __tablename__='transactions'; __table_args__=(UniqueConstraint('tenant_id','source_transaction_id'),ForeignKeyConstraint(['tenant_id','customer_id'],['customer_data.customers.tenant_id','customer_data.customers.id']),{'schema':'customer_data'})
    id=idcol(); tenant_id=tenantcol(); customer_id=Column(UUID(as_uuid=True),nullable=False); source_transaction_id=Column(String(200),nullable=False)
    transaction_date=Column(Date,nullable=False); amount=Column(Numeric(16,2),nullable=False)
class ImportBatch(Base):
    __tablename__='import_batches'; __table_args__={'schema':'ingestion'}
    id=idcol(); tenant_id=tenantcol(); filename=Column(String(255),nullable=False); status=Column(String(30),nullable=False,default='UPLOADED')
    dataset_type = Column(String(30), nullable=True)
    content_sha256 = Column(String(64), nullable=True)
    rows_received = Column(Integer, nullable=True)
    rows_inserted = Column(Integer, nullable=True)
    rows_skipped = Column(Integer, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
class MetricSnapshot(Base):
    __tablename__='metric_snapshots'; __table_args__={'schema':'analytics'}
    id=idcol(); tenant_id=tenantcol(); dataset_version=Column(Integer,nullable=False); metrics=Column(JSONB,nullable=False)
class Opportunity(Base):
    __tablename__='opportunities'; __table_args__={'schema':'intelligence'}
    id=idcol(); tenant_id=tenantcol(); title=Column(String(250),nullable=False); evidence=Column(JSONB,nullable=False)
class Job(Base):
    __tablename__='jobs'; __table_args__={'schema':'operations'}
    id=idcol(); tenant_id=tenantcol(); kind=Column(String(50),nullable=False); status=Column(String(30),nullable=False,default='PENDING'); payload=Column(JSONB,nullable=False,default=dict)

