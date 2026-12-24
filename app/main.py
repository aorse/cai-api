import os

import psycopg
from fastapi import FastAPI, HTTPException

app = FastAPI()

from app.upload_preview import router as upload_router
app.include_router(upload_router)

from app.ai_mapping import router as mapping_router
app.include_router(mapping_router)

from app.data_validation import router as validation_router
app.include_router(validation_router)

from app.transactional_import import router as import_router
app.include_router(import_router)

from app.import_history import router as history_router
app.include_router(history_router)

from app.api.analytics import router as analytics_router
app.include_router(analytics_router)

from app.api.rfm import router as rfm_router
app.include_router(rfm_router)

from app.api.snapshots import router as snapshots_router
app.include_router(snapshots_router)

# ---
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/db")
def database_health():
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise HTTPException(
            status_code=503,
            detail="Database not configured"
        )

    try:
        with psycopg.connect(
            database_url,
            connect_timeout=5
        ) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                result = cursor.fetchone()

        if result == (1,):
            return {"database": "connected"}

        raise HTTPException(
            status_code=503,
            detail="Database check failed"
        )

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable"
        )

# ---- temp ----
import os
import psycopg
from fastapi import HTTPException

@app.get("/health/runtime-db")
def runtime_database_health():
    url = os.getenv("CAI_RUNTIME_DATABASE_URL")

    if not url:
        raise HTTPException(
            status_code=503,
            detail="Runtime database not configured"
        )

    try:
        with psycopg.connect(
            url,
            connect_timeout=5
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT
                        current_user,
                        current_database()
                """)
                role, database = cur.fetchone()

        if role != "cai_runtime":
            raise HTTPException(
                status_code=503,
                detail="Unexpected database role"
            )

        return {
            "status": "connected",
            "role": role,
            "database": database
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Runtime database unavailable"
        )
