"""CAI Phase E: synthetic-only transactional import with file-level dedup."""
import csv
import hashlib
import io
import json
import os
import secrets
import uuid
from datetime import date
from decimal import Decimal
from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile
import psycopg
from psycopg.types.json import Jsonb
from app.data_validation import FIELDS, MAX_BYTES, MAX_ROWS, validate_row

router = APIRouter(prefix='/v1/imports', tags=['imports'])
TEST_TENANT = uuid.UUID('11111111-1111-4111-8111-111111111111')

@router.post('/commit')
async def commit_csv(file: UploadFile = File(...), dataset_type: str = Form(...),
                     mapping_json: str = Form(...), confirmed: bool = Form(False),
                     x_cai_import_token: str | None = Header(default=None)):
    if os.getenv('CAI_IMPORT_MODE') != 'synthetic_test':
        raise HTTPException(503, 'Import disabled')
    token = os.getenv('CAI_IMPORT_TEST_TOKEN')
    if not token or not x_cai_import_token or not secrets.compare_digest(token, x_cai_import_token):
        raise HTTPException(403, 'Import not authorized')
    if not confirmed:
        raise HTTPException(409, 'Mapping confirmation required')
    if dataset_type not in FIELDS:
        raise HTTPException(422, 'Unsupported dataset')
    if not file.filename or not file.filename.lower().endswith('.csv'):
        raise HTTPException(400, 'CSV required')
    try:
        mapping = json.loads(mapping_json)
    except ValueError:
        raise HTTPException(422, 'Invalid mapping JSON')
    if not isinstance(mapping, dict) or not mapping or any(not isinstance(k,str) or not isinstance(v,str) for k,v in mapping.items()):
        raise HTTPException(422, 'Invalid mapping')
    fields = FIELDS[dataset_type]
    if (set(mapping.values()) - (fields['required'] | fields['optional']) or
        fields['required'] - set(mapping.values()) or len(set(mapping.values())) != len(mapping)):
        raise HTTPException(422, 'Invalid or incomplete mapping')
    try:
        content = await file.read(MAX_BYTES+1)
    finally:
        await file.close()
    if len(content) > MAX_BYTES:
        raise HTTPException(413, 'File exceeds 2 MiB')
    try:
        text = content.decode('utf-8-sig')
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=',;\t|')
        reader = csv.DictReader(io.StringIO(text, newline=''), dialect=dialect)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)) or not all(k in headers for k in mapping):
            raise ValueError('CSV headers do not match mapping')
        records, seen = [], set()
        for n,row in enumerate(reader,1):
            if n > MAX_ROWS or None in row or any(v is None for v in row.values()):
                raise ValueError(f'Invalid CSV row {n}')
            problems = validate_row(row,mapping,dataset_type,seen,n)
            if problems:
                raise ValueError(f'Invalid row {n}: {problems[0]["issue"]}')
            records.append({dst:row[src].strip() for src,dst in mapping.items()})
        if not records:
            raise ValueError('No data rows')
    except (UnicodeError,csv.Error,ValueError) as exc:
        raise HTTPException(422,str(exc))
    url = os.getenv('CAI_RUNTIME_DATABASE_URL')
    if not url or os.getenv('CAI_TEST_TENANT_ID') != str(TEST_TENANT):
        raise HTTPException(503,'Runtime connection not configured')
    digest = hashlib.sha256(content+b'\x00'+dataset_type.encode()+b'\x00'+json.dumps(mapping,sort_keys=True).encode()).hexdigest()
    try:
        with psycopg.connect(url,connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user')
                role,su,bypass = cur.fetchone()
                if role != 'cai_runtime' or su or bypass:
                    raise RuntimeError('Restricted role required')
                cur.execute("SELECT set_config('app.tenant_id',%s,true)",(str(TEST_TENANT),))
                lock_key = int.from_bytes(bytes.fromhex(digest[:16]),'big',signed=True)
                cur.execute('SELECT pg_advisory_xact_lock(%s)',(lock_key,))
                cur.execute('''SELECT id FROM ingestion.import_batches WHERE tenant_id=%s
                    AND dataset_type=%s AND content_sha256=%s AND status='COMPLETED' LIMIT 1''',
                    (TEST_TENANT,dataset_type,digest))
                prior=cur.fetchone()
                if prior:
                    return {'status':'already_imported','batch_id':str(prior[0]),'tenant':'CAI_TEST_A',
                            'dataset_type':dataset_type,'rows_received':len(records),
                            'inserted':0,'skipped_identical':len(records),'stored':True}
                inserted=skipped=0
                for rec in records:
                    if dataset_type=='customers':
                        key=rec['customer_id']; attrs={k:v for k,v in rec.items() if k!='customer_id' and v}
                        cur.execute('SELECT attributes FROM customer_data.customers WHERE tenant_id=%s AND customer_key=%s',(TEST_TENANT,key))
                        existing=cur.fetchone()
                        if existing:
                            if existing[0]!=attrs:
                                raise ValueError(f'Existing customer differs: {key}')
                            skipped+=1
                        else:
                            cur.execute('''INSERT INTO customer_data.customers(id,tenant_id,customer_key,attributes)
                                VALUES (%s,%s,%s,%s)''',(uuid.uuid4(),TEST_TENANT,key,Jsonb(attrs)))
                            inserted+=1
                    else:
                        key=rec['transaction_id']
                        cur.execute('SELECT id FROM customer_data.customers WHERE tenant_id=%s AND customer_key=%s',(TEST_TENANT,rec['customer_id']))
                        customer=cur.fetchone()
                        if not customer:
                            raise ValueError(f'Customer not found: {key}')
                        amount=Decimal(rec['amount']); when=date.fromisoformat(rec['transaction_date'])
                        cur.execute('''SELECT customer_id,transaction_date,amount FROM customer_data.transactions
                            WHERE tenant_id=%s AND source_transaction_id=%s''',(TEST_TENANT,key))
                        existing=cur.fetchone()
                        if existing:
                            if existing!=(customer[0],when,amount):
                                raise ValueError(f'Existing transaction differs: {key}')
                            skipped+=1
                        else:
                            cur.execute('''INSERT INTO customer_data.transactions
                                (id,tenant_id,customer_id,source_transaction_id,transaction_date,amount)
                                VALUES (%s,%s,%s,%s,%s,%s)''',(uuid.uuid4(),TEST_TENANT,customer[0],key,when,amount))
                            inserted+=1
                batch=uuid.uuid4()
                cur.execute('''INSERT INTO ingestion.import_batches
                    (id,tenant_id,filename,status,dataset_type,content_sha256,rows_received,rows_inserted,rows_skipped)
                    VALUES (%s,%s,%s,'COMPLETED',%s,%s,%s,%s,%s)''',
                    (batch,TEST_TENANT,file.filename[:255],dataset_type,digest,len(records),inserted,skipped))
        return {'status':'committed','batch_id':str(batch),'tenant':'CAI_TEST_A',
                'dataset_type':dataset_type,'rows_received':len(records),'inserted':inserted,
                'skipped_identical':skipped,'stored':True}
    except ValueError as exc:
        raise HTTPException(409,str(exc))
    except (psycopg.Error,RuntimeError):
        raise HTTPException(503,'Import transaction failed; no changes committed')
