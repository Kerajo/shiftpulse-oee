from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from oee.api.schemas import RunSnapshot, RunUpdates, error
from oee.db import get_session
from oee.replay.repository import latest_run, run_updates

router = APIRouter(tags=["Прогоны"])
DatabaseSession = Annotated[Session, Depends(get_session)]


@router.get(
    "/api/runs/latest", response_model=RunSnapshot | None, summary="Получить последний начатый прогон",
    description="До первого события эмулятора возвращает null.",
)
def read_latest_run(session: DatabaseSession) -> dict | None:
    return latest_run(session)


@router.get(
    "/api/runs/{run_id}", response_model=RunUpdates, summary="Прочитать счётчики и новые события",
    description="Возьмите run_id из /api/runs/latest. Первый запрос использует after=0, последующие — next_after.",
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
