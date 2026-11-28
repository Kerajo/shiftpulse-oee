from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from oee.db import get_session
from oee.domain.events import ReplayEventBody
from oee.replay.repository import ReplayConflict, ReplayShiftNotFound, accept_event
from oee.security import require_replay_token

router = APIRouter()


@router.post("/events", dependencies=[Depends(require_replay_token)])
def ingest_event(
    event: Annotated[ReplayEventBody, Body(discriminator="type")],
    session: Annotated[Session, Depends(get_session)],
) -> dict:
    try:
        result = accept_event(session, event)
    except ReplayConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ReplayShiftNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    session.commit()
    return result
