from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from oee.api.schemas import DecisionRequest, DecisionSaved, MachineId, ShiftChoice, ShiftId, ShiftSummary, StopDetail, StopId, error
from oee.config import get_settings
from oee.data.csv_import import DataImportError
from oee.data.models import ShiftRecord
from oee.data.repository import get_shift_summary, get_stop_detail, import_s01, save_decision
from oee.db import get_session

router = APIRouter(tags=["Смена"])
DatabaseSession = Annotated[Session, Depends(get_session)]
shift_path = "/api/shifts/{machine_id}/{shift_id}"
stop_path = f"{shift_path}/stops/{{record_id}}"


@router.get("/api/shifts", response_model=list[ShiftChoice], summary="Список смен для обзора")
def available_shifts(session: DatabaseSession) -> list:
    query = select(ShiftRecord.machine_id, ShiftRecord.shift_id).order_by(ShiftRecord.shift_id, ShiftRecord.machine_id)
    return list(session.execute(query).mappings())


@router.post(
    "/api/import/s01", response_model=ShiftSummary, summary="Перечитать семь CSV смены S01",
    description="Загружает файлы стенда. Повторный импорт сохраняет решения мастера.",
    responses={422: error("Ошибка в исходном CSV. Имя файла указано в detail.")},
)
def refresh_s01(session: DatabaseSession) -> dict:
    try:
        summary = import_s01(session, get_settings().data_dir)
    except DataImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    session.commit()
    return summary


@router.get(
    shift_path, response_model=ShiftSummary, summary="Получить выпуск, OEE и остановки смены",
    description="Время указано в секундах, распределение по причинам — в минутах. Коэффициенты выражены в долях.",
    responses={404: error("Смена или станок не найдены.")},
)
def read_shift(machine_id: MachineId, shift_id: ShiftId, session: DatabaseSession) -> dict:
    summary = get_shift_summary(session, machine_id, shift_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="Смена не найдена.")
    return summary


@router.get(
    stop_path, response_model=StopDetail, summary="Открыть остановку и привязанные к ней записи",
    responses={404: error("Интервал STOP не найден.")},
)
def read_stop(machine_id: MachineId, shift_id: ShiftId, record_id: StopId, session: DatabaseSession) -> dict:
    detail = get_stop_detail(session, machine_id, shift_id, record_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Остановка не найдена.")
    return detail


@router.put(
    f"{stop_path}/decision", response_model=DecisionSaved, summary="Сохранить причину простоя",
    description="Решение мастера имеет приоритет над подсказкой при распределении минут.",
    responses={404: error("Интервал STOP не найден.")},
)
def overwrite_decision(
    machine_id: MachineId, shift_id: ShiftId, record_id: StopId, body: DecisionRequest, session: DatabaseSession
) -> dict:
    if not save_decision(session, machine_id, shift_id, record_id, body.category):
        raise HTTPException(status_code=404, detail="Остановка не найдена.")
    session.commit()
    return {"decision": body.category}
