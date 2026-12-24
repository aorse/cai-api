# IMPORTANT: verify physical names against the tested 0.4.0 A queries.py before deployment.
# The query deliberately applies as_of_date to transactions, not to customer registration.
RFM_SQL = """
SELECT c.customer_key,
       MAX(t.transaction_date)::date AS last_purchase_date,
       COUNT(t.id)::integer AS frequency,
       COALESCE(SUM(t.amount), 0)::numeric AS monetary
FROM customer_data.customers AS c
LEFT JOIN customer_data.transactions AS t
  ON t.tenant_id = c.tenant_id
 AND t.customer_id = c.id
 AND t.transaction_date::date <= %(as_of_date)s
WHERE c.tenant_id = %(tenant_id)s
  AND (%(scope)s = 'all' OR left(c.customer_key, 3) = 'F_C')
GROUP BY c.id, c.customer_key
ORDER BY c.customer_key
"""
