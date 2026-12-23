"""Release 0.3.0 Phase A: authenticated CSV preview, no persistence."""
import csv
import io
import os
import secrets
from fastapi import APIRouter, File, Header, HTTPException, UploadFile

router = APIRouter(prefix='/v1/imports', tags=['imports'])
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 100000
PREVIEW_ROWS = 5

@router.post('/preview')
async def preview_csv(file: UploadFile = File(...), x_cai_test_token: str | None = Header(default=None)):
    expected = os.getenv('CAI_UPLOAD_TEST_TOKEN')
    if not expected or not x_cai_test_token or not secrets.compare_digest(expected, x_cai_test_token):
        raise HTTPException(403, 'Preview not authorized')
    if not file.filename or not file.filename.lower().endswith('.csv'):
        raise HTTPException(400, 'Only CSV is supported in phase A')
    try:
        data = await file.read(MAX_BYTES + 1)
    finally:
        await file.close()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, 'File exceeds 2 MiB phase A limit')
    if not data:
        raise HTTPException(400, 'Empty file')
    try:
        text = data.decode('utf-8-sig')
        sample = text[:8192]
        dialect = csv.Sniffer().sniff(sample, delimiters=',;\t|')
        reader = csv.reader(io.StringIO(text, newline=''), dialect)
        header = next(reader)
        if not header or any(not h.strip() for h in header):
            raise ValueError('Missing or empty header')
        if len(set(header)) != len(header):
            raise ValueError('Duplicate column names')
        if len(header) > 100:
            raise ValueError('Too many columns')
        count = 0
        preview = []
        for row in reader:
            if not row or all(not v.strip() for v in row):
                continue
            if len(row) != len(header):
                raise ValueError(f'Invalid column count on data row {count + 1}')
            count += 1
            if count > MAX_ROWS:
                raise ValueError('Too many rows')
            if len(preview) < PREVIEW_ROWS:
                # No actual values returned in this first safe API iteration.
                preview.append({'row_number': count, 'populated_columns': sum(bool(v.strip()) for v in row)})
        return {'status': 'validated', 'filename': file.filename, 'columns': header,
                'rows': count, 'delimiter': dialect.delimiter, 'preview_metadata': preview,
                'stored': False, 'ai_processed': False}
    except (UnicodeError, csv.Error, StopIteration, ValueError) as exc:
        raise HTTPException(422, f'CSV validation failed: {exc}') from exc
