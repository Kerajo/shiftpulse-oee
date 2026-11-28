import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from oee.api.schemas import RunSnapshot, RunUpdates, error
from oee.db import get_session
from oee.replay.repository import ReplayShiftNotFound, latest_run, run_updates
from oee.replay.worker import configured_speed, start_web_replay

router = APIRouter(tags=["Прогоны"])
DatabaseSession = Annotated[Session, Depends(get_session)]


@router.post(
    "/api/runs/start", response_model=RunSnapshot, summary="Запустить демонстрацию смены S01",
    description="Возвращает первый снимок или уже начатый веб-прогон. Сервер воспроизводит S01 и разбирает "
    "остановки настроенным классификатором, когда поступили исходные записи. Закрытие вкладки сохраняет ход прогона.",
    responses={404: error("Режим demo выключен или смена не загружена."),
               503: error("Некорректная настройка скорости эмулятора.")},
)
def start_run(session: DatabaseSession) -> dict:
    if os.getenv("OEE_MODE") != "demo":
        raise HTTPException(404, "Демонстрация отключена.")
    try:
        speed = configured_speed()
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from exc
    try:
        result = start_web_replay(session, speed)
    except ReplayShiftNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    session.commit()
    return result


@router.get(
    "/api/runs/latest", response_model=RunSnapshot | None, summary="Получить последний начатый прогон",
    description="До первого события эмулятора возвращает null.",
)
def read_latest_run(session: DatabaseSession) -> dict | None:
    return latest_run(session)


@router.get(
    "/api/runs/{run_id}", response_model=RunUpdates, summary="Прочитать счётчики и новые события",
    description="Возьмите run_id из /api/runs/latest. Первый запрос использует after=0, последующие — next_after. "
    "events содержит новые события станка, diagnostics — все доступные к этому моменту диагностические записи прогона. "
    "После завершения станка продолжайте запросы до diagnostics_pending=false, чтобы получить запоздавший ответ модели.",
    responses={404: error("Прогон не найден.")},
)
def read_run(
    run_id: str, session: DatabaseSession,
    after: Annotated[int, Query(ge=0, le=2147483647, description="Последний полученный номер события.")] = 0,
) -> dict:
    result = run_updates(session, run_id, after)
    if result is None:
        raise HTTPException(status_code=404, detail="Прогон не найден.")
    return result
