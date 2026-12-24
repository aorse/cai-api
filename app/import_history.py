"""CAI Phase E: authenticated technical import history, read-only."""
import os
import secrets
import uuid
import psycopg
from fastapi import APIRouter, Header, HTTPException, Query

router = APIRouter(prefix='/v1/imports', tags=['imports'])
TEST_TENANT = uuid.UUID('11111111-1111-4111-8111-111111111111')

@router.get('/history')
def import_history(limit: int = Query(20, ge=1, le=100),
                   x_cai_import_token: str | None = Header(default=None)):
    expected = os.getenv('CAI_IMPORT_TEST_TOKEN')
    if not expected or not x_cai_import_token or not secrets.compare_digest(expected, x_cai_import_token):
        raise HTTPException(403, 'History not authorized')
    url = os.getenv('CAI_RUNTIME_DATABASE_URL')
    if not url or os.getenv('CAI_TEST_TENANT_ID') != str(TEST_TENANT):
        raise HTTPException(503, 'Runtime database or test tenant not configured')
    try:
        with psycopg.connect(url, connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT current_user')
                if cur.fetchone()[0] != 'cai_runtime':
                    raise RuntimeError('Restricted role required')
                cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TEST_TENANT),))
                cur.execute('''SELECT id, filename, status, dataset_type, content_sha256,
                                      rows_received, rows_inserted, rows_skipped, created_at
                               FROM ingestion.import_batches
                               WHERE tenant_id=%s ORDER BY created_at DESC, id DESC LIMIT %s''', (TEST_TENANT, limit))
                rows = cur.fetchall()
        return {'tenant': 'CAI_TEST_A', 'items': [
            {'batch_id': str(r[0]), 'filename': r[1], 'status': r[2], 'dataset_type': r[3],
             'content_sha256': r[4], 'rows_received': r[5], 'rows_inserted': r[6],
             'rows_skipped': r[7], 'created_at': r[8].isoformat() if r[8] else None}
            for r in rows]}
    except (psycopg.Error, RuntimeError):
        raise HTTPException(503, 'History unavailable')
