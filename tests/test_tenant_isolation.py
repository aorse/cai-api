"""CAI-DB-008: isolated, rollback-only PostgreSQL RLS acceptance test.
Run as: python tests/test_tenant_isolation.py
Requires DATABASE_URL and psycopg[binary]. Never commit credentials.
"""
import os
import sys
import uuid
import psycopg
from psycopg import sql

TENANT_A = uuid.UUID('11111111-1111-4111-8111-111111111111')
TENANT_B = uuid.UUID('22222222-2222-4222-8222-222222222222')
EXPECTED_A = 'CUSTOMER_A_001'
EXPECTED_B = 'CUSTOMER_B_001'


def check(conn, label, tenant_id, expected):
    # Each test has a fresh transaction and an explicit rollback.
    with conn.transaction(force_rollback=True):
        with conn.cursor() as cur:
            cur.execute('SET LOCAL ROLE cai_runtime')
            cur.execute('SELECT current_user')
            role = cur.fetchone()[0]
            if role != 'cai_runtime':
                raise AssertionError(f'{label}: effective role {role!r} != cai_runtime')
            if tenant_id is not None:
                cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))
            cur.execute('SELECT customer_key FROM customer_data.customers ORDER BY customer_key')
            visible = [r[0] for r in cur.fetchall()]
            if visible != expected:
                raise AssertionError(f'{label}: visible {visible!r}; expected {expected!r}')
            print(f'{label}: PASS (role={role}, visible={visible})', flush=True)


def check_cross_tenant_insert(conn):
    # A cannot insert a customer tagged as B. No data persists.
    with conn.transaction(force_rollback=True):
        with conn.cursor() as cur:
            cur.execute('SET LOCAL ROLE cai_runtime')
            cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(TENANT_A),))
            try:
                with conn.transaction():  # savepoint, so expected error does not abort outer transaction
                    cur.execute('''INSERT INTO customer_data.customers
                        (id, tenant_id, customer_key, attributes)
                        VALUES (%s, %s, %s, '{}'::jsonb)''',
                        (uuid.uuid4(), TENANT_B, 'CAI_RLS_NEGATIVE_TEST'))
            except psycopg.errors.InsufficientPrivilege:
                print('CROSS-TENANT INSERT: PASS (blocked by RLS)', flush=True)
            else:
                raise AssertionError('CROSS-TENANT INSERT: unexpectedly succeeded')


def main():
    url = os.getenv('DATABASE_URL')
    if not url:
        print('ERROR: DATABASE_URL missing', file=sys.stderr)
        return 2
    try:
        with psycopg.connect(url, connect_timeout=10, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT current_user, current_database()')
                login_role, db = cur.fetchone()
            print(f'Database={db}; login_role={login_role}; test_role=cai_runtime', flush=True)
            check(conn, 'TENANT A', TENANT_A, [EXPECTED_A])
            check(conn, 'TENANT B', TENANT_B, [EXPECTED_B])
            check(conn, 'NO TENANT', None, [])
            check_cross_tenant_insert(conn)
        print('CAI-DB-008: ALL TESTS PASSED', flush=True)
        return 0
    except Exception as exc:
        print(f'CAI-DB-008: FAILED: {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
