from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from oee.db import get_session
from oee.replay.repository import latest_run, run_updates

router = APIRouter()
DatabaseSession = Annotated[Session, Depends(get_session)]


@router.get("/api/runs/latest")
def read_latest_run(session: DatabaseSession) -> dict | None:
    return latest_run(session)


@router.get("/api/runs/{run_id}")
def read_run(run_id: str, session: DatabaseSession, after: Annotated[int, Query(ge=0)] = 0) -> dict:
    result = run_updates(session, run_id, after)
    if result is None:
        raise HTTPException(status_code=404, detail="Прогон не найден.")
    return result
