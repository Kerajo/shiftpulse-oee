from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from oee.api import classifier, event, run, shift
from oee.config import get_settings
from oee.data.repository import import_s01
from oee.db import get_engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    with Session(get_engine()) as session:
        import_s01(session, get_settings().data_dir)
        session.commit()
    yield
    get_engine().dispose()


app = FastAPI(title="OEE S01", lifespan=lifespan)

for router in (shift.router, classifier.router, event.router, run.router):
    app.include_router(router)


@app.get("/livez")
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/api/readyz")
def readiness() -> dict[str, str]:
    try:
        with Session(get_engine()) as session:
            version = session.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    except SQLAlchemyError as exc:
        raise HTTPException(503, "База данных ещё не готова.") from exc
    if version != "0001_oee":
        raise HTTPException(503, "Миграции базы данных ещё не применены.")
    return {"status": "ready"}
