import logging

from config import Settings
from database.database import get_connection
from api.schemas.companies import CompanyIn, CompanyResult
from api.mappers import *
from services.batch_processing import process_api_batch
from fastapi import FastAPI, Depends, HTTPException
from services.batch_processing import BatchProcessingError
from api.schemas import CompanyIn

settings = Settings.from_env()
app = FastAPI()
log = logging.getLogger("ingest")

DEFAULT_MAX_CALLS = 100


def get_db():
    conn = get_connection(settings.database_url)
    try:
        yield conn
    finally:
        conn.close()


@app.post("/companies", response_model=list[CompanyResult])
def score(rows: list[CompanyIn], conn=Depends(get_db)) -> list[dict]:
    try:
        batch = process_api_batch(conn, rows, settings)
    except BatchProcessingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    # Return the icp_score & qualification result back as Response body
    return batch_to_results(batch)
