from datetime import date
from decimal import Decimal
from uuid import UUID
from app.analytics.snapshot_engine import prepare_snapshot


def test_reference_dataset():
    customers = [UUID(int=i) for i in range(1, 6)]
    purchases = [
        (0, '2025-06-10', '120.50'), (1, '2025-06-11', '89.90'),
        (0, '2025-07-15', '45.00'), (2, '2025-07-20', '199.99'),
        (3, '2025-08-01', '75.00'), (4, '2025-08-05', '149.50'),
        (1, '2025-09-10', '35.00'), (2, '2025-09-15', '59.90')]
    rows = []
    for i, (idx, when, amount) in enumerate(purchases):
        rows.append((customers[idx], f'F_C{idx+1:03d}', UUID(int=100+i), f'F_T{i+1:03d}', date.fromisoformat(when), Decimal(amount)))
    a, metrics, rfm = prepare_snapshot(rows, date(2025, 10, 1))
    b, _, _ = prepare_snapshot(list(reversed(rows)), date(2025, 10, 1))
    assert a == b and len(a) == 64
    assert metrics['total_customers'] == 5
    assert metrics['total_transactions'] == 8
    assert metrics['total_revenue'] == '774.79'
    assert metrics['average_order_value'] == '96.85'
    assert len(rfm) == 5


def test_nonbuyer_and_empty():
    rows = [(UUID(int=1), 'X', None, None, None, None)]
    _, metrics, rfm = prepare_snapshot(rows, date(2025, 10, 1))
    assert metrics['average_order_value'] is None
    assert rfm[0]['recency_days'] is None
    assert rfm[0]['rfm_code'] is None
    _, empty, none = prepare_snapshot([], date(2025, 10, 1))
    assert empty['total_customers'] == 0 and none == []


def test_fingerprint_changes_with_amount():
    base = (UUID(int=1), 'X', UUID(int=2), 'TX', date(2025, 1, 1))
    x, _, _ = prepare_snapshot([(*base, Decimal('10.00'))], date(2025, 10, 1))
    y, _, _ = prepare_snapshot([(*base, Decimal('11.00'))], date(2025, 10, 1))
    assert x != y
