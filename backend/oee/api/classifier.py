from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from oee.api.schemas import MachineId, ShiftId, StopId, error
from oee.classifier import classify_stop
from oee.data.models import ReplayDiagnostic, ReplayRun
from oee.data.repository import get_stop_detail, same_evidence, save_suggestion
from oee.db import get_session
from oee.domain.shift import Suggestion

router = APIRouter(tags=["Классификация"])


def replay_suggestion(session: Session, machine_id: str, shift_id: str, stop: dict) -> Suggestion | None:
    query = select(ReplayDiagnostic).join(ReplayRun).where(
        ReplayRun.machine_id == machine_id, ReplayRun.shift_id == shift_id,
        ReplayDiagnostic.stop_id == stop["record_id"], ReplayDiagnostic.completed_at.is_not(None),
    ).order_by(ReplayRun.created_at.desc())
    for job in session.scalars(query):
        if job.suggestion and job.suggestion.get("status") == "ok" and same_evidence(job.evidence, stop):
            return Suggestion.model_validate(job.suggestion)
    return None


@router.post(
    "/api/shifts/{machine_id}/{shift_id}/stops/{record_id}/suggestion", response_model=Suggestion,
    summary="Предложить причину по сообщению станка и заметке мастера",
    description=(
        "По умолчанию используется GPT-6 Luna через OpenAI Responses API. "
        "Поля provider и model указывают источник полученной подсказки. "
        "При противоречии ответ содержит needs_clarification=true. "
        "При сбое вернётся status=error, мастер может выбрать причину вручную."
    ),
    responses={404: error("Интервал STOP не найден."), 409: error("Исходные записи изменились во время анализа.")},
)
def request_suggestion(
    machine_id: MachineId, shift_id: ShiftId, record_id: StopId, session: Session = Depends(get_session), reuse: bool = False,
) -> Suggestion:
    stop = get_stop_detail(session, machine_id, shift_id, record_id)
    if stop is None:
        raise HTTPException(404, "Остановка не найдена")
    if reuse and stop["suggestion"]:
        return Suggestion.model_validate(stop["suggestion"])
    cached = replay_suggestion(session, machine_id, shift_id, stop) if reuse else None
    # Освобождаем транзакцию на время запроса к модели.
    # Перед сохранением сверяем исходные записи под блокировкой на случай повторного импорта.
    session.rollback()

    suggestion = cached or classify_stop(stop)
    current = get_stop_detail(session, machine_id, shift_id, record_id, lock=True)
    if current is None:
        raise HTTPException(404, "Остановка не найдена")
    if not same_evidence(stop, current):
        raise HTTPException(409, "Исходные записи обновились. Запросите причину ещё раз.")
    if reuse and current["suggestion"]:
        return Suggestion.model_validate(current["suggestion"])
    if not save_suggestion(session, machine_id, shift_id, record_id, suggestion.model_dump()):
        raise HTTPException(404, "Остановка не найдена")
    session.commit()
    return suggestion
