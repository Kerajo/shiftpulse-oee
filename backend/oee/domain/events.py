from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from oee.domain.shift import MachineState, SourceTime

EventID = Annotated[str, Field(min_length=1, max_length=100)]


class SourceEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)

    run_id: EventID
    event_id: EventID
    machine_id: EventID
    shift_id: EventID
    occurred_at: SourceTime


class StateChanged(SourceEvent):
    type: Literal["state_changed"] = "state_changed"
    state: MachineState
    record_id: EventID


class CycleCompleted(SourceEvent):
    type: Literal["cycle_completed"] = "cycle_completed"
    cycle_no: Annotated[int, Field(strict=True, gt=0)]
    produced: Annotated[int, Field(strict=True, ge=0, le=2147483647)]


class ShiftFinished(SourceEvent):
    type: Literal["shift_finished"] = "shift_finished"


ReplayEventBody = StateChanged | CycleCompleted | ShiftFinished
EVENT_PRIORITY = {"cycle_completed": 0, "state_changed": 1, "shift_finished": 2}


def event_order(event: ReplayEventBody) -> tuple[datetime, int]:
    return event.occurred_at, EVENT_PRIORITY[event.type]
