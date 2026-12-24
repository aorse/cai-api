"""CAI 0.3.0 Phase C: deterministic CSV validation, no persistence."""
import csv
import io
import json
import os
import secrets
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile

router = APIRouter(prefix='/v1/imports', tags=['imports'])
FIELDS = {
    'customers': {'required': {'customer_id'}, 'optional': {'province', 'age_band', 'acquisition_date', 'customer_segment'}},
    'transactions': {'required': {'transaction_id', 'customer_id', 'transaction_date', 'amount'}, 'optional': {'category', 'channel'}},
}
MAX_BYTES = 2 * 1024 * 1024
MAX_ERRORS = 50
MAX_ROWS = 100000

def valid_date(value):
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False

def validate_row(row, mapping, kind, seen, number):
    errors = []
    values = {dst: row[src].strip() for src, dst in mapping.items()}
    for field in FIELDS[kind]['required']:
        if not values.get(field):
            errors.append({'row': number, 'field': field, 'issue': 'missing_value'})
    key_field = 'customer_id' if kind == 'customers' else 'transaction_id'
    key = values.get(key_field)
    if key:
        if key in seen:
            errors.append({'row': number, 'field': key_field, 'issue': 'duplicate_in_file'})
        seen.add(key)
    for field in ('acquisition_date', 'transaction_date'):
        if values.get(field) and not valid_date(values[field]):
            errors.append({'row': number, 'field': field, 'issue': 'invalid_iso_date'})
    if kind == 'transactions' and values.get('amount'):
        amount = values['amount']
        try:
            dec = Decimal(amount)
            if not dec.is_finite() or dec < 0 or dec.as_tuple().exponent < -2:
                raise InvalidOperation()
        except (InvalidOperation, ValueError):
            errors.append({'row': number, 'field': 'amount', 'issue': 'invalid_nonnegative_decimal'})
    return errors

@router.post('/validate')
async def validate_csv(file: UploadFile = File(...), dataset_type: str = Form(...),
                       mapping_json: str = Form(...), confirmed: bool = Form(False),
                       x_cai_test_token: str | None = Header(default=None)):
    expected = os.getenv('CAI_UPLOAD_TEST_TOKEN')
    if not expected or not x_cai_test_token or not secrets.compare_digest(expected, x_cai_test_token):
        raise HTTPException(403, 'Validation not authorized')
    if dataset_type not in FIELDS:
        raise HTTPException(422, 'Unsupported dataset type')
    if not file.filename or not file.filename.lower().endswith('.csv'):
        raise HTTPException(400, 'Only CSV supported')
    try:
        mapping = json.loads(mapping_json)
    except ValueError:
        raise HTTPException(422, 'Invalid mapping JSON')
    if not isinstance(mapping, dict) or not mapping or any(not isinstance(k, str) or not isinstance(v, str) for k,v in mapping.items()):
        raise HTTPException(422, 'Mapping must be a nonempty string-to-string object')
    allowed = FIELDS[dataset_type]['required'] | FIELDS[dataset_type]['optional']
    if any(dst not in allowed for dst in mapping.values()) or len(set(mapping.values())) != len(mapping):
        raise HTTPException(422, 'Unknown or duplicate destination field')
    missing = sorted(FIELDS[dataset_type]['required'] - set(mapping.values()))
    if missing:
        raise HTTPException(422, 'Missing required mappings: ' + ', '.join(missing))
    try:
        content = await file.read(MAX_BYTES + 1)
    finally:
        await file.close()
    if len(content) > MAX_BYTES:
        raise HTTPException(413, 'File exceeds 2 MiB')
    try:
        text = content.decode('utf-8-sig')
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=',;\t|')
        reader = csv.DictReader(io.StringIO(text, newline=''), dialect=dialect)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)) or not all(src in headers for src in mapping):
            raise ValueError('CSV headers do not match mapping or contain duplicates')
        total = 0; valid = 0; errors = []; seen = set()
        for row in reader:
            if None in row:
                row_errors = [{'row': total + 1, 'field': '*', 'issue': 'extra_columns'}]
            elif any(value is None for value in row.values()):
                row_errors = [{'row': total + 1, 'field': '*', 'issue': 'missing_columns'}]
            else:
                row_errors = validate_row(row, mapping, dataset_type, seen, total + 1)
            total += 1
            if total > MAX_ROWS:
                raise ValueError('Too many rows')
            if not row_errors:
                valid += 1
            errors.extend(row_errors[:max(0, MAX_ERRORS-len(errors))])
        invalid = total-valid
        return {'dataset_type': dataset_type, 'rows_analyzed': total, 'valid_rows': valid,
                'invalid_rows': invalid, 'errors': errors, 'errors_truncated': invalid > MAX_ERRORS,
                'mapping_confirmed': confirmed, 'ready_for_import': bool(confirmed and total > 0 and invalid == 0),
                'stored': False, 'status': 'validated' if confirmed and total > 0 and invalid == 0 else 'requires_review'}
    except (UnicodeError, csv.Error, ValueError) as exc:
        raise HTTPException(422, f'CSV validation failed: {exc}')
