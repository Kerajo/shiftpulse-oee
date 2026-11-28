from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from oee.classifier import classify_stop
from oee.data.repository import get_stop_detail, save_suggestion
from oee.db import get_session
from oee.domain.shift import Suggestion

router = APIRouter()


@router.post("/api/shifts/{machine_id}/{shift_id}/stops/{record_id}/suggestion", response_model=Suggestion)
def request_suggestion(
    machine_id: str, shift_id: str, record_id: str, session: Session = Depends(get_session),
) -> Suggestion:
    stop = get_stop_detail(session, machine_id, shift_id, record_id)
    if stop is None:
        raise HTTPException(404, "Остановка не найдена")
    session.rollback()

    suggestion = classify_stop(stop)
    current = get_stop_detail(session, machine_id, shift_id, record_id, lock=True)
    if current is None:
        raise HTTPException(404, "Остановка не найдена")
    if any(stop[key] != current[key] for key in ("start", "end", "messages", "notes")):
        raise HTTPException(409, "Исходные записи обновились. Запросите причину ещё раз.")
    if not save_suggestion(session, machine_id, shift_id, record_id, suggestion.model_dump()):
        raise HTTPException(404, "Остановка не найдена")
    session.commit()
    return suggestion
