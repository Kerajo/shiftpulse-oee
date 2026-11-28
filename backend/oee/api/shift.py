from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from oee.config import get_settings
from oee.data.csv_import import DataImportError
from oee.data.repository import get_shift_summary, get_stop_detail, import_s01, save_decision
from oee.db import get_session
from oee.domain.shift import Category

router = APIRouter()
DatabaseSession = Annotated[Session, Depends(get_session)]
shift_path = "/api/shifts/{machine_id}/{shift_id}"
stop_path = f"{shift_path}/stops/{{record_id}}"


class DecisionRequest(BaseModel):
    category: Category


@router.post("/api/import/s01")
def refresh_s01(session: DatabaseSession) -> dict:
    try:
        summary = import_s01(session, get_settings().data_dir)
    except DataImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    session.commit()
    return summary


@router.get(shift_path)
def read_shift(machine_id: str, shift_id: str, session: DatabaseSession) -> dict:
    summary = get_shift_summary(session, machine_id, shift_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="Смена не найдена.")
    return summary


@router.get(stop_path)
def read_stop(machine_id: str, shift_id: str, record_id: str, session: DatabaseSession) -> dict:
    detail = get_stop_detail(session, machine_id, shift_id, record_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Остановка не найдена.")
    return detail


@router.put(f"{stop_path}/decision")
def overwrite_decision(
    machine_id: str, shift_id: str, record_id: str, body: DecisionRequest, session: DatabaseSession
) -> dict:
    if not save_decision(session, machine_id, shift_id, record_id, body.category):
        raise HTTPException(status_code=404, detail="Остановка не найдена.")
    session.commit()
    return {"decision": body.category}
