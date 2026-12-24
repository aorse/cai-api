"""0.4.0 C2: consistent read, canonical fingerprint, atomic snapshot write."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from uuid import uuid4

from app.analytics.rfm_engine import build_rfm

ALGORITHM_VERSION = 'customer-analytics-rfm-1.0'
# All customers in scope; purchases through as_of_date. No historical customer-registration filter.
SOURCE_SQL = """
SELECT c.id, c.customer_key, t.id, t.source_transaction_id, t.transaction_date, t.amount
FROM customer_data.customers c
LEFT JOIN customer_data.transactions t
  ON t.customer_id = c.id AND t.tenant_id = c.tenant_id
 AND t.transaction_date <= %(as_of_date)s
WHERE c.tenant_id = %(tenant_id)s
  AND (%(scope)s = 'all' OR left(c.customer_key, 3) = 'F_C')
ORDER BY c.id, t.id
"""

LOOKUP_SQL = """
SELECT id FROM analytics.customer_analytics_snapshots
WHERE tenant_id=%(tenant_id)s AND scope=%(scope)s AND as_of_date=%(as_of_date)s
AND algorithm_version=%(algorithm_version)s AND source_fingerprint=%(fingerprint)s
"""


def _money(value):
    return Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def prepare_snapshot(source_rows, as_of_date: date):
    """Input rows: (customer_uuid, key, txn_uuid|None, source_id|None, date|None, amount|None)."""
    canonical = []
    grouped = {}
    for cid, key, tid, source_id, when, amount in source_rows:
        cid, key = str(cid), str(key)
        entry = grouped.setdefault(cid, {'key': key, 'purchases': []})
        if entry['key'] != key:
            raise ValueError('Inconsistent customer key')
        if tid is None:
            canonical.append([cid, key, None])
            continue
        if when is None or when > as_of_date or amount is None:
            raise ValueError('Invalid transaction')
        amt = _money(str(amount))
        if amt < 0:
            raise ValueError('Negative amount not supported')
        entry['purchases'].append((when, amt))
        canonical.append([cid, key, str(tid), str(source_id), when.isoformat(), str(amt)])
    canonical.sort(key=lambda x: json.dumps(x, separators=(',', ':'), ensure_ascii=False))
    fingerprint = sha256(json.dumps(canonical, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()
    rfm_rows = []
    for cid, data in sorted(grouped.items()):
        purchases = data['purchases']
        rfm_rows.append((cid, max((d for d, _ in purchases), default=None),
                         len(purchases), sum((m for _, m in purchases), Decimal('0'))))
    rfm = build_rfm(rfm_rows, as_of_date)
    transactions = sum(x['frequency'] for x in rfm)
    buyers = sum(x['frequency'] > 0 for x in rfm)
    total = sum((Decimal(x['monetary']) for x in rfm), Decimal('0'))
    def ratio(denominator):
        return str(_money(total / denominator)) if denominator else None
    metrics = {
        'total_customers': len(rfm), 'purchasing_customers': buyers,
        'total_transactions': transactions, 'total_revenue': str(_money(total)),
        'average_order_value': ratio(transactions), 'revenue_per_customer': ratio(buyers),
        'purchase_frequency': str(_money(Decimal(transactions) / buyers)) if buyers else None,
        'customers_without_purchases': len(rfm) - buyers,
    }
    return fingerprint, metrics, rfm


def create_snapshot(conn, tenant_id, scope, as_of_date):
    """Caller supplies restricted psycopg connection. One READ COMMITTED transaction with serialized source read.

    Returns (status, snapshot_id, metrics, customer_count).
    """
    if scope not in ('all', 'test'):
        raise ValueError('Invalid scope')
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))
            # Serialize identical requests before taking source snapshot. Transaction-scoped advisory lock.
            lock_key = f'{tenant_id}|{scope}|{as_of_date}|{ALGORITHM_VERSION}'
            cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (lock_key,))
            cur.execute(SOURCE_SQL, {'tenant_id': tenant_id, 'scope': scope, 'as_of_date': as_of_date})
            fingerprint, metrics, rfm = prepare_snapshot(cur.fetchall(), as_of_date)
            params = {'tenant_id': tenant_id, 'scope': scope, 'as_of_date': as_of_date,
                      'algorithm_version': ALGORITHM_VERSION, 'fingerprint': fingerprint}
            cur.execute(LOOKUP_SQL, params)
            existing = cur.fetchone()
            if existing:
                return 'already_exists', str(existing[0]), metrics, len(rfm)
            snapshot_id = uuid4()
            cur.execute("""INSERT INTO analytics.customer_analytics_snapshots
              (id,tenant_id,scope,as_of_date,algorithm_version,source_fingerprint,metrics,status)
              VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,'COMPLETED')""",
              (snapshot_id, tenant_id, scope, as_of_date, ALGORITHM_VERSION, fingerprint,
               json.dumps(metrics, separators=(',', ':'))))
            for rec in rfm:
                cur.execute("""INSERT INTO analytics.customer_rfm_snapshots
                  (id,tenant_id,snapshot_id,customer_id,recency_days,frequency,monetary,r_score,f_score,m_score,rfm_code)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                  (uuid4(), tenant_id, snapshot_id, rec['customer_id'], rec['recency_days'],
                   rec['frequency'], rec['monetary'], rec['r_score'], rec['f_score'],
                   rec['m_score'], rec['rfm_code']))
            return 'created', str(snapshot_id), metrics, len(rfm)
