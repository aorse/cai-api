"""Restricted synthetic-pilot analytics endpoint; read-only."""
import os
import secrets
import uuid
import psycopg
from fastapi import APIRouter, Header, HTTPException, Query
from app.analytics.queries import SUMMARY_SQL
from app.analytics.customer_metrics import calculate_summary

router = APIRouter(prefix='/v1/analytics', tags=['analytics'])
TEST_TENANT = uuid.UUID('11111111-1111-4111-8111-111111111111')

@router.get('/customers/summary')
def customer_summary(scope: str = Query('all', pattern='^(all|test)$'),
                     x_cai_analytics_token: str | None = Header(default=None)):
    token = os.getenv('CAI_ANALYTICS_TEST_TOKEN')
    if not token or not x_cai_analytics_token or not secrets.compare_digest(token, x_cai_analytics_token):
        raise HTTPException(403, 'Analytics not authorized')
    if scope == 'test' and os.getenv('CAI_ANALYTICS_TEST_SCOPE_ENABLED') != 'true':
        raise HTTPException(403, 'Test scope disabled')
    if os.getenv('CAI_TEST_TENANT_ID') != str(TEST_TENANT):
        raise HTTPException(503, 'Test tenant configuration invalid')
    url = os.getenv('CAI_RUNTIME_DATABASE_URL')
    if not url:
        raise HTTPException(503, 'Runtime database unavailable')
    try:
        with psycopg.connect(url, connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user')
                role, superuser, bypass = cur.fetchone()
                if role != 'cai_runtime' or superuser or bypass:
                    raise RuntimeError('Restricted role required')
                cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TEST_TENANT),))
                cur.execute(SUMMARY_SQL, {'tenant_id': TEST_TENANT, 'scope': scope})
                row = cur.fetchone()
        metrics = calculate_summary(*row)
        return {'tenant': 'CAI_TEST_A', 'scope': scope, 'metrics': metrics}
    except (psycopg.Error, RuntimeError, ValueError):
        raise HTTPException(503, 'Analytics unavailable')
