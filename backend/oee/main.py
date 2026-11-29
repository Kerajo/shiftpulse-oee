import asyncio
import os
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from oee.api import classifier, event, notifications, report, run, shift
from oee.api.schemas import ApiAlive, ApiReady, error
from oee.config import get_settings
from oee.data.csv_import import load_shift, read_rows
from oee.data.repository import import_s01, store_shift
from oee.domain.shift import ShiftHeader
from oee.db import get_engine
from oee.replay.diagnostics import DiagnosticWorker
from oee.replay.worker import ReplayWorker


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Обзор и отчёты читают смены сразу после импорта CSV. Демонстрация воспроизводит эти же данные
    # по событиям и хранит ход каждого запуска отдельно.
    with Session(get_engine()) as session:
        import_s01(session, get_settings().data_dir)
        if advanced := os.getenv("ADVANCED_DATA_DIR"):
            directory = Path(advanced)
            for shift_header in read_rows(directory / "shifts.csv", ShiftHeader):
                store_shift(session, load_shift(directory, shift_header))
        session.commit()
    stopping = asyncio.Event()
    tasks = []
    if os.getenv("OEE_MODE") == "demo":
        tasks = [asyncio.create_task(worker(get_engine()).serve(stopping)) for worker in (ReplayWorker, DiagnosticWorker)]
    try:
        yield
    finally:
        stopping.set()
        await asyncio.gather(*tasks)
        get_engine().dispose()


app = FastAPI(
    title="ShiftPulse OEE",
    version="0.1.0",
    description="API смен S01–S10 станков TPA-01 и TPA-02. Для первого запроса используйте "
    "GET /api/shifts/TPA-01/S01. Идентификатор первого простоя — S01-D0.",
    openapi_url="/api/openapi.json",
    docs_url=None,
    redoc_url=None,
    openapi_tags=[
        {"name": "Смена", "description": "Импорт, выпуск, OEE, интервалы и решение мастера."},
        {"name": "Отчёты", "description": "Сводные показатели производства за период по всем станкам."},
        {"name": "Классификация", "description": "Подсказка причины остановки по записям двух источников."},
        {"name": "Прогоны", "description": "Состояние эмулятора и лента полученных событий."},
        {"name": "Состояние сервиса", "description": "Готовность API и базы данных."},
        {"name": "Внутренний API", "description": "Через веб-порт эти маршруты закрыты. Вызывает сеть Compose."},
    ],
    lifespan=lifespan,
)

for router in (shift.router, classifier.router, event.router, run.router, report.router, notifications.router):
    app.include_router(router)


@app.get("/openapi.json", include_in_schema=False)
def original_openapi_url() -> dict:
    return app.openapi()


@app.get("/livez", response_model=ApiAlive, tags=["Внутренний API"], summary="Проверить процесс API")
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@app.get(
    "/api/readyz", response_model=ApiReady, tags=["Состояние сервиса"], summary="Проверить готовность базы и API",
    responses={503: error("База недоступна или миграции ещё не применены.")},
)
def readiness() -> dict[str, str]:
    try:
        with Session(get_engine()) as session:
            version = session.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    except SQLAlchemyError as exc:
        raise HTTPException(503, "База данных ещё не готова.") from exc
    if version != "0005_remove_demo_reset":
        raise HTTPException(503, "Миграции базы данных ещё не применены.")
    return {"status": "ready"}
