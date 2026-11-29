from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from oee.data.models import ReplayDiagnostic, ReplayRun, StopReview
from oee.db import get_session
from oee.domain.shift import Category

router = APIRouter(tags=["Смена"])


class Notice(BaseModel):
    machine_id: str
    shift_id: str
    kind: Literal["confirm", "clarify", "unavailable", "finished"]
    stop_id: str | None = None
    category: Category | None = None
    run_id: str | None = None


@router.get("/api/notifications", summary="Действия мастера и завершённые демонстрации")
def notifications(session: Annotated[Session, Depends(get_session)]) -> list[Notice]:
    latest = select(
        ReplayRun.run_id, ReplayRun.machine_id, ReplayRun.shift_id, ReplayRun.finished, ReplayRun.playback_at,
        func.row_number().over(partition_by=(ReplayRun.machine_id, ReplayRun.shift_id),
                               order_by=(ReplayRun.created_at.desc(), ReplayRun.run_id.desc())).label("position"),
    ).subquery()
    results = {}
    completed = []
    for row in session.execute(select(latest).where(latest.c.position == 1)):
        if row.finished:
            completed.append(Notice(machine_id=row.machine_id, shift_id=row.shift_id, kind="finished", run_id=row.run_id))
    replay_results = (
        select(latest.c.machine_id, latest.c.shift_id, ReplayDiagnostic.stop_id, ReplayDiagnostic.suggestion)
        .join(ReplayDiagnostic, ReplayDiagnostic.run_id == latest.c.run_id)
        .where(latest.c.position == 1, ReplayDiagnostic.completed_at <= latest.c.playback_at,
               ReplayDiagnostic.suggestion.is_not(None))
    )
    for machine, shift, stop, proposal in session.execute(replay_results):
        results[machine, shift, stop] = proposal

    # Свежая подсказка из stop_reviews имеет приоритет над результатом прогона.
    # После решения мастера напоминание по этой остановке больше не нужно.
    for review in session.scalars(select(StopReview)):
        key = (review.machine_id, review.shift_id, review.record_id)
        if review.decision:
            results.pop(key, None)
        elif review.suggestion:
            results[key] = review.suggestion

    notices = []
    for (machine, shift, stop), suggestion in sorted(results.items()):
        if suggestion.get("status") == "error":
            kind = "unavailable"
        elif suggestion.get("needs_clarification"):
            kind = "clarify"
        elif suggestion.get("category"):
            kind = "confirm"
        else:
            continue
        notices.append(Notice(machine_id=machine, shift_id=shift, stop_id=stop,
                              kind=kind, category=suggestion.get("category")))
    return notices + completed
