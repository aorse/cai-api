from datetime import date
from app.analytics.rfm_engine import build_rfm, score_values


def test_raw_metrics_and_nonbuyer():
    rows = [('F_C001', date(2025, 7, 15), 2, '165.50'),
            ('F_C002', date(2025, 9, 10), 2, '124.90'),
            ('F_C003', date(2025, 9, 15), 2, '259.89'),
            ('F_C004', date(2025, 8, 1), 1, '75.00'),
            ('F_C005', date(2025, 8, 5), 1, '149.50'),
            ('NO_BUY', None, 0, 0)]
    out = build_rfm(rows, date(2025, 10, 1))
    assert out[0]['recency_days'] == 78
    assert out[0]['frequency'] == 2
    assert out[0]['monetary'] == '165.50'
    assert out[-1]['rfm_code'] is None
    assert sum(int(x['frequency']) for x in out) == 8
    assert sum(float(x['monetary']) for x in out) == 774.79


def test_ties_and_small_population():
    assert score_values([10, 10, 10]) == [3, 3, 3]
    assert score_values([1, 1, 2]) == [1, 1, 5]
    assert score_values([1, 1, 2], False) == [5, 5, 1]
    assert build_rfm([], date(2025, 10, 1)) == []


def test_future_purchase_rejected():
    import pytest
    with pytest.raises(ValueError):
        build_rfm([('X', date(2026, 1, 1), 1, 10)], date(2025, 10, 1))
