from datetime import date
from decimal import Decimal, ROUND_HALF_UP


def score_values(values, higher_is_better=True):
    """Tie-preserving empirical quintiles; no artificial splitting of equal values."""
    if not values:
        return []
    distinct = sorted(set(values))
    if len(distinct) == 1:
        return [3] * len(values)
    # Rank distinct values, not individual customers: ties always share a score.
    scores = {value: 1 + (4 * i // (len(distinct) - 1)) for i, value in enumerate(distinct)}
    return [scores[v] if higher_is_better else 6 - scores[v] for v in values]


def build_rfm(rows, as_of_date: date):
    """rows: (customer_key, last_purchase_date, frequency, monetary)."""
    records = []
    for customer_key, last_date, frequency, monetary in rows:
        frequency = int(frequency or 0)
        monetary = Decimal(str(monetary or 0))
        if frequency < 0 or monetary < 0:
            raise ValueError('Negative frequency or monetary amount')
        if last_date is not None and hasattr(last_date, 'date'):
            last_date = last_date.date()
        if frequency == 0:
            if last_date is not None or monetary != 0:
                raise ValueError('Inconsistent nonbuyer')
            recency = None
        else:
            if last_date is None or last_date > as_of_date:
                raise ValueError('Missing or future last purchase')
            recency = (as_of_date - last_date).days
        records.append({'customer_id': str(customer_key), 'recency_days': recency,
                        'frequency': frequency, 'monetary': str(monetary.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))})
    buyers = [r for r in records if r['frequency'] > 0]
    r_scores = score_values([r['recency_days'] for r in buyers], False)
    f_scores = score_values([r['frequency'] for r in buyers])
    m_scores = score_values([Decimal(r['monetary']) for r in buyers])
    for rec, r, f, m in zip(buyers, r_scores, f_scores, m_scores):
        rec.update({'r_score': r, 'f_score': f, 'm_score': m, 'rfm_code': f'{r}{f}{m}'})
    for rec in records:
        if rec['frequency'] == 0:
            rec.update({'r_score': None, 'f_score': None, 'm_score': None, 'rfm_code': None})
    return records
