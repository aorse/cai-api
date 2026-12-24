"""Pure Decimal arithmetic; no AI and no persistence."""
from decimal import Decimal, ROUND_HALF_UP

MONEY = Decimal('0.01')
RATIO = Decimal('0.01')

def calculate_summary(total_customers: int, purchasing_customers: int,
                      total_transactions: int, total_revenue: Decimal) -> dict:
    if not (0 <= purchasing_customers <= total_customers and total_transactions >= purchasing_customers):
        raise ValueError('Inconsistent customer/transaction counts')
    revenue = Decimal(total_revenue)
    def divide(numerator, denominator, quantum):
        return str((Decimal(numerator) / Decimal(denominator)).quantize(quantum, rounding=ROUND_HALF_UP)) if denominator else None
    return {
        'total_customers': total_customers,
        'purchasing_customers': purchasing_customers,
        'total_transactions': total_transactions,
        'total_revenue': str(revenue.quantize(MONEY, rounding=ROUND_HALF_UP)),
        'average_order_value': divide(revenue, total_transactions, MONEY),
        'revenue_per_customer': divide(revenue, purchasing_customers, MONEY),
        'purchase_frequency': divide(total_transactions, purchasing_customers, RATIO),
        'customers_without_purchases': total_customers - purchasing_customers,
    }
