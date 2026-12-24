"""Fixed, read-only SQL for Customer Analytics 0.4.0 A."""
SUMMARY_SQL = """
WITH scoped_customers AS (
    SELECT id FROM customer_data.customers
    WHERE tenant_id = %(tenant_id)s
      AND (%(scope)s = 'all' OR left(customer_key, 3) = 'F_C')
),
customer_totals AS (
    SELECT count(*) AS total_customers FROM scoped_customers
),
transaction_totals AS (
    SELECT count(t.id) AS total_transactions,
           count(DISTINCT t.customer_id) AS purchasing_customers,
           coalesce(sum(t.amount), 0::numeric) AS total_revenue
    FROM customer_data.transactions t
    JOIN scoped_customers c ON c.id = t.customer_id
    WHERE t.tenant_id = %(tenant_id)s
)
SELECT c.total_customers, t.purchasing_customers, t.total_transactions,
       t.total_revenue
FROM customer_totals c CROSS JOIN transaction_totals t
"""
