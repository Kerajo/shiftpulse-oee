import os
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from oee.api.schemas import ReplaySpeed, RunSnapshot, RunUpdates, ShiftChoice, StartReplay, error
from oee.data.models import ReplayRun, ShiftRecord
from oee.replay.diagnostics import restore_cleared_diagnostics
from oee.db import get_session
from oee.replay.repository import ReplayConflict, ReplayShiftNotFound, latest_run, run_updates
from oee.replay.worker import configured_speed, set_replay_speed, start_web_replay

router = APIRouter(tags=["Прогоны"])
DatabaseSession = Annotated[Session, Depends(get_session)]


@router.get("/api/runs/options", response_model=list[ShiftChoice], summary="Доступные смены для запуска")
def run_options(session: DatabaseSession) -> list:
    query = select(ShiftRecord.machine_id, ShiftRecord.shift_id).order_by(ShiftRecord.shift_id, ShiftRecord.machine_id)
    return [dict(row) for row in session.execute(query).mappings()]


@router.post(
    "/api/runs/start", response_model=RunSnapshot, summary="Запустить демонстрацию выбранной смены",
    description="Можно выбрать любую смену из /api/runs/options. Без тела запроса запускается S01.",
    responses={404: error("Режим demo выключен или смена не загружена."),
               409: error("Конфликт событий прогона."), 503: error("Некорректная настройка скорости эмулятора.")},
)
def start_run(session: DatabaseSession, choice: StartReplay | None = None) -> dict:
    if os.getenv("OEE_MODE") != "demo":
        raise HTTPException(404, "Демонстрация отключена.")
    try:
        speed = configured_speed()
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from exc
    try:
        result = start_web_replay(session, speed, **choice.model_dump()) if choice else start_web_replay(session, speed)
    except ReplayConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ReplayShiftNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    session.commit()
    return result


@router.put("/api/runs/{run_id}/speed", response_model=ReplaySpeed, summary="Изменить скорость демонстрации")
def change_speed(run_id: str, body: ReplaySpeed, session: DatabaseSession) -> ReplaySpeed:
    if os.getenv("OEE_MODE") != "demo":
        raise HTTPException(404, "Демонстрация отключена.")
    run = session.get(ReplayRun, run_id, with_for_update=True)
    if run is None:
        raise HTTPException(404, "Прогон не найден.")
    if run.finished or run.web_speed is None:
        raise HTTPException(409, "Скорость можно изменить только во время веб-прогона.")
    set_replay_speed(run, body.speed_multiplier, datetime.now(timezone.utc))
    session.commit()
    return body


@router.get(
    "/api/runs/latest", response_model=RunSnapshot | None, summary="Получить последний начатый прогон",
    description="Укажите станок и смену, чтобы получить их последний прогон. Без фильтров возвращается последний "
                "прогон по всем сменам. Если подходящих прогонов ещё нет, возвращается null.",
)
def read_latest_run(
    session: DatabaseSession,
    machine_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    shift_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
) -> dict | None:
    if (machine_id is None) != (shift_id is None):
        raise HTTPException(422, "Укажите станок и смену вместе.")
    shift = (machine_id, shift_id) if machine_id is not None and shift_id is not None else None
    return latest_run(session, shift)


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


@router.post("/api/runs/{run_id}/diagnostics/restore", response_model=RunUpdates,
             summary="Восстановить очищенные разборы остановок")
def restore_diagnostics(run_id: str, session: DatabaseSession, after: Annotated[int, Query(ge=0)] = 0) -> dict:
    if os.getenv("OEE_MODE") != "demo":
        raise HTTPException(404, "Демонстрация отключена.")
    run = session.get(ReplayRun, run_id)
    if run is None:
        raise HTTPException(404, "Прогон не найден.")
    restore_cleared_diagnostics(session, run)
    session.commit()
    return run_updates(session, run_id, after)
