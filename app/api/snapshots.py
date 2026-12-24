"""Explicit, token-protected synthetic tenant snapshot creation endpoint."""
import os
import secrets
from datetime import date
from uuid import UUID

import psycopg
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.analytics.snapshot_engine import create_snapshot

router = APIRouter(tags=['analytics snapshots'])
TEST_TENANT = UUID('11111111-1111-4111-8111-111111111111')

class SnapshotRequest(BaseModel):
    scope: str = Field(pattern='^(all|test)$')
    as_of_date: date

@router.post('/v1/analytics/snapshots')
def generate_snapshot(body: SnapshotRequest, x_cai_analytics_token: str | None = Header(default=None)):
    token = os.getenv('CAI_ANALYTICS_TEST_TOKEN')
    if not token or not x_cai_analytics_token or not secrets.compare_digest(token, x_cai_analytics_token):
        raise HTTPException(403, 'Analytics not authorized')
    if os.getenv('CAI_SNAPSHOT_MODE') != 'synthetic_test':
        raise HTTPException(403, 'Snapshot writes disabled')
    if body.scope == 'test' and os.getenv('CAI_ANALYTICS_TEST_SCOPE_ENABLED') != 'true':
        raise HTTPException(403, 'Test scope disabled')
    if os.getenv('CAI_TEST_TENANT_ID') != str(TEST_TENANT):
        raise HTTPException(503, 'Test tenant configuration invalid')
    url = os.getenv('CAI_RUNTIME_DATABASE_URL')
    if not url:
        raise HTTPException(503, 'Runtime database unavailable')
    try:
        with psycopg.connect(url, connect_timeout=8) as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute('SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user')
                    role, superuser, bypass = cur.fetchone()
                    if role != 'cai_runtime' or superuser or bypass:
                        raise RuntimeError('Restricted role required')
            status, sid, metrics, n = create_snapshot(conn, TEST_TENANT, body.scope, body.as_of_date)
        return {'status': status, 'snapshot_id': sid, 'tenant': 'CAI_TEST_A',
                'scope': body.scope, 'as_of_date': body.as_of_date.isoformat(),
                'customers': n, 'metrics': metrics}
    except (psycopg.Error, RuntimeError, ValueError):
        raise HTTPException(503, 'Snapshot unavailable')
