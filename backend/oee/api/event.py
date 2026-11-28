from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from oee.api.schemas import EventReceipt, error
from oee.db import get_session
from oee.domain.events import ReplayEventBody
from oee.replay.repository import ReplayConflict, ReplayShiftNotFound, accept_event
from oee.security import require_replay_token

router = APIRouter(tags=["Внутренний API"])


@router.post(
    "/events", dependencies=[Depends(require_replay_token)], response_model=EventReceipt,
    summary="Принять одно событие эмулятора",
    description="Доступен сервису replay внутри Compose. Подтверждение возвращается после записи в PostgreSQL. "
    "Повтор того же event_id с тем же содержимым возвращает прежний seq.",
    responses={
        401: error("Отсутствует или неверен Bearer-токен эмулятора."),
        404: error("Смена не найдена или режим demo выключен."),
        409: error("Конфликт события с историей прогона."),
        503: error("Секрет эмулятора недоступен."),
    },
)
def ingest_event(
    event: Annotated[
        ReplayEventBody,
        Body(
            discriminator="type",
            json_schema_extra={"required": ["type"]},
            openapi_examples={
                "start": {
                    "summary": "Первое событие S01",
                    "value": {
                        "type": "state_changed", "machine_id": "TPA-01", "shift_id": "S01",
                        "run_id": "demo-1", "event_id": "state:S01-R0",
                        "occurred_at": "2026-11-01T08:00:00+05:00", "state": "RUN", "record_id": "S01-R0",
                    },
                },
            },
        ),
    ],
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
