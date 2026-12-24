from decimal import Decimal
from app.analytics.customer_metrics import calculate_summary

def test_reference_dataset():
    m = calculate_summary(5, 5, 8, Decimal('774.79'))
    assert m == {
        'total_customers': 5, 'purchasing_customers': 5,
        'total_transactions': 8, 'total_revenue': '774.79',
        'average_order_value': '96.85', 'revenue_per_customer': '154.96',
        'purchase_frequency': '1.60', 'customers_without_purchases': 0,
    }

def test_empty():
    m = calculate_summary(0, 0, 0, Decimal('0'))
    assert m['total_revenue'] == '0.00'
    assert m['average_order_value'] is None
    assert m['revenue_per_customer'] is None
    assert m['purchase_frequency'] is None

def test_nonbuyers():
    m = calculate_summary(7, 5, 8, Decimal('774.79'))
    assert m['customers_without_purchases'] == 2
