from oee.domain.events import CycleCompleted, ReplayEventBody, ShiftFinished, StateChanged, event_order
from oee.domain.shift import ShiftData


INITIAL_DISPLAY_SECONDS = 1.0


def playback_offset(event: ReplayEventBody, first: ReplayEventBody, speed: float) -> float:
    return (event.occurred_at - first.occurred_at).total_seconds() / speed


def build_events(data: ShiftData, run_id: str) -> list[ReplayEventBody]:
    source = {
        "run_id": run_id,
        "machine_id": data.shift.machine_id,
        "shift_id": data.shift.shift_id,
    }
    events: list[ReplayEventBody] = [
        StateChanged(
            **source,
            event_id=f"state:{interval.record_id}",
            occurred_at=interval.start,
            record_id=interval.record_id,
            state=interval.state,
        )
        for interval in data.intervals
    ]
    events.extend(
        CycleCompleted(
            **source,
            event_id=f"cycle:{cycle.cycle_no}",
            occurred_at=cycle.end,
            cycle_no=cycle.cycle_no,
            produced=cycle.produced,
        )
        for cycle in data.cycles
    )
    events.append(ShiftFinished(**source, event_id="shift:finished", occurred_at=data.shift.end))
    return sorted(events, key=event_order)
