import os
import secrets
from datetime import date
from uuid import UUID

import psycopg
from fastapi import APIRouter, Header, HTTPException, Query

from app.analytics.rfm_engine import build_rfm
from app.analytics.rfm_queries import RFM_SQL

router = APIRouter(tags=['analytics'])
TEST_TENANT = UUID('11111111-1111-4111-8111-111111111111')


@router.get('/v1/analytics/customers/rfm')
def customer_rfm(scope: str = Query('all', pattern='^(all|test)$'),
                 as_of_date: date | None = None,
                 limit: int = Query(100, ge=1, le=1000),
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
    reference_date = as_of_date or date.today()
    try:
        with psycopg.connect(url, connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user')
                role, superuser, bypass = cur.fetchone()
                if role != 'cai_runtime' or superuser or bypass:
                    raise RuntimeError('Restricted role required')
                cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TEST_TENANT),))
                cur.execute(RFM_SQL, {'tenant_id': TEST_TENANT, 'scope': scope, 'as_of_date': reference_date})
                rows = cur.fetchall()
        result = build_rfm(rows, reference_date)
        return {'tenant': 'CAI_TEST_A', 'scope': scope, 'as_of_date': reference_date.isoformat(),
                'total_customers': len(result), 'items': result[:limit], 'limit': limit}
    except (psycopg.Error, RuntimeError, ValueError):
        raise HTTPException(503, 'RFM unavailable')
