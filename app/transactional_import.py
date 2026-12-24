"""CAI 0.3.0 Phase D - restricted synthetic-data transactional import.
Requires existing app.data_validation from Phase C. No customer-facing auth.
"""
import csv
import io
import json
import os
import secrets
import uuid
from datetime import date
from decimal import Decimal
from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile
import psycopg
from psycopg import errors
from app.data_validation import FIELDS, MAX_BYTES, MAX_ROWS, validate_row

router = APIRouter(prefix='/v1/imports', tags=['imports'])


def parse_and_validate(content: bytes, dataset_type: str, mapping: dict):
    if len(content) > MAX_BYTES:
        raise HTTPException(413, 'File exceeds 2 MiB')
    try:
        text = content.decode('utf-8-sig')
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=',;\t|')
        reader = csv.DictReader(io.StringIO(text, newline=''), dialect=dialect)
        headers = reader.fieldnames or []
        if not headers or len(headers) != len(set(headers)) or not all(k in headers for k in mapping):
            raise ValueError('CSV headers do not match mapping')
        records, seen = [], set()
        for number, row in enumerate(reader, 1):
            if number > MAX_ROWS:
                raise ValueError('Too many rows')
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f'Invalid CSV column count at row {number}')
            issues = validate_row(row, mapping, dataset_type, seen, number)
            if issues:
                raise ValueError(f'Validation failed at row {number}: {issues[0]["issue"]} ({issues[0]["field"]})')
            records.append({dst: row[src].strip() for src, dst in mapping.items()})
        if not records:
            raise ValueError('No data rows')
        return records
    except (UnicodeError, csv.Error, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/commit')
async def commit_csv(file: UploadFile = File(...), dataset_type: str = Form(...),
                     mapping_json: str = Form(...), confirmed: bool = Form(False),
                     x_cai_import_token: str | None = Header(default=None)):
    # Explicit development-only gate: no real customer data until full auth + backup.
    if os.getenv('CAI_IMPORT_MODE') != 'synthetic_test':
        raise HTTPException(503, 'Import is disabled')
    expected = os.getenv('CAI_IMPORT_TEST_TOKEN')
    if not expected or not x_cai_import_token or not secrets.compare_digest(expected, x_cai_import_token):
        raise HTTPException(403, 'Import not authorized')
    if not confirmed:
        raise HTTPException(409, 'Mapping confirmation required')
    if dataset_type not in FIELDS:
        raise HTTPException(422, 'Unsupported dataset type')
    if not file.filename or not file.filename.lower().endswith('.csv'):
        raise HTTPException(400, 'CSV required')
    try:
        mapping = json.loads(mapping_json)
    except ValueError:
        raise HTTPException(422, 'Invalid mapping JSON')
    if not isinstance(mapping, dict) or not mapping or any(not isinstance(k, str) or not isinstance(v, str) for k, v in mapping.items()):
        raise HTTPException(422, 'Invalid mapping')
    allowed = FIELDS[dataset_type]['required'] | FIELDS[dataset_type]['optional']
    if any(v not in allowed for v in mapping.values()) or len(set(mapping.values())) != len(mapping):
        raise HTTPException(422, 'Invalid or ambiguous mapping')
    if FIELDS[dataset_type]['required'] - set(mapping.values()):
        raise HTTPException(422, 'Missing required mapping')
    try:
        content = await file.read(MAX_BYTES + 1)
    finally:
        await file.close()
    records = parse_and_validate(content, dataset_type, mapping)
    url = os.getenv('CAI_RUNTIME_DATABASE_URL')
    tenant_str = os.getenv('CAI_TEST_TENANT_ID')
    if not url or not tenant_str:
        raise HTTPException(503, 'Runtime database or test tenant not configured')
    try:
        tenant = uuid.UUID(tenant_str)
    except ValueError:
        raise HTTPException(503, 'Invalid test tenant configuration')
    # No tenant ID from caller; restricted runtime credentials mandatory.
    try:
        with psycopg.connect(url, connect_timeout=8) as conn:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute('SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user')
                    role, superuser, bypass = cur.fetchone()
                    if role != 'cai_runtime' or superuser or bypass:
                        raise RuntimeError('Database connection must use restricted cai_runtime role')
                    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant),))
                    # Refuse cross-tenant or unknown test configuration by checking synthetic tenant A only.
                    if tenant != uuid.UUID('11111111-1111-4111-8111-111111111111'):
                        raise RuntimeError('Only CAI_TEST_A is enabled in this technical pilot')
                    inserted = skipped = 0
                    for record in records:
                        if dataset_type == 'customers':
                            key = record['customer_id']
                            attrs = {k: v for k, v in record.items() if k != 'customer_id' and v}
                            cur.execute('SELECT attributes FROM customer_data.customers WHERE tenant_id=%s AND customer_key=%s', (tenant, key))
                            existing = cur.fetchone()
                            if existing:
                                if existing[0] != attrs:
                                    raise ValueError(f'Existing customer differs: {key}')
                                skipped += 1
                            else:
                                cur.execute('''INSERT INTO customer_data.customers(id,tenant_id,customer_key,attributes)
                                               VALUES (%s,%s,%s,%s)''', (uuid.uuid4(), tenant, key, psycopg.types.json.Jsonb(attrs)))
                                inserted += 1
                        else:
                            key = record['transaction_id']
                            cur.execute('''SELECT c.id FROM customer_data.customers c
                                           WHERE c.tenant_id=%s AND c.customer_key=%s''', (tenant, record['customer_id']))
                            customer = cur.fetchone()
                            if not customer:
                                raise ValueError(f'Customer not found for transaction: {key}')
                            cur.execute('''SELECT customer_id, transaction_date, amount FROM customer_data.transactions
                                           WHERE tenant_id=%s AND source_transaction_id=%s''', (tenant, key))
                            existing = cur.fetchone()
                            value = Decimal(record['amount'])
                            txdate = date.fromisoformat(record['transaction_date'])
                            if existing:
                                if existing != (customer[0], txdate, value):
                                    raise ValueError(f'Existing transaction differs: {key}')
                                skipped += 1
                            else:
                                cur.execute('''INSERT INTO customer_data.transactions
                                  (id,tenant_id,customer_id,source_transaction_id,transaction_date,amount)
                                  VALUES (%s,%s,%s,%s,%s,%s)''', (uuid.uuid4(), tenant, customer[0], key, txdate, value))
                                inserted += 1
                    cur.execute('''INSERT INTO ingestion.import_batches(id,tenant_id,filename,status)
                                   VALUES (%s,%s,%s,%s)''', (uuid.uuid4(), tenant, file.filename[:255], 'COMPLETED'))
        return {'status': 'committed', 'dataset_type': dataset_type, 'tenant': 'CAI_TEST_A',
                'rows_received': len(records), 'inserted': inserted, 'skipped_identical': skipped,
                'stored': True}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (psycopg.Error, RuntimeError):
        # Do not leak SQL, credentials or tenant details to caller.
        raise HTTPException(503, 'Import transaction failed; no changes committed')
