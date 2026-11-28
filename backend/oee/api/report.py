from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from oee.data.report import get_shift_report
from oee.db import get_session
from oee.domain.report import ShiftReport

router = APIRouter(tags=["Отчёты"])


@router.get(
    "/api/reports/shifts", response_model=ShiftReport,
    summary="Отчёт по сменам за выбранный период",
    description="Даты начала смен включительно по времени предприятия (UTC+05:00). "
    "Коэффициенты выражены в долях, длительности — в секундах. Категории учитывают решения мастеров.",
)
def report(
    session: Annotated[Session, Depends(get_session)],
    date_from: date | None = None,
    date_to: date | None = None,
    machine_id: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
) -> ShiftReport:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "Дата начала периода должна быть не позже даты окончания.")
    return get_shift_report(session, date_from, date_to, machine_id)
