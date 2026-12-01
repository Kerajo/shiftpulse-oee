from datetime import datetime
from math import isclose

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from oee.data.models import ReplayEvent, ReplayRun, ShiftRecord
from oee.data.repository import get_shift_data
from oee.domain.events import CycleCompleted, ReplayEventBody, ShiftFinished, StateChanged, event_order
from oee.replay.diagnostics import diagnostic_feed, utc

MAX_DB_INTEGER = 2**31 - 1


class ReplayConflict(ValueError):
    pass


class ReplayShiftNotFound(ValueError):
    pass


def _locked_run(session: Session, run_id: str) -> ReplayRun | None:
    return session.scalar(select(ReplayRun).where(ReplayRun.run_id == run_id).with_for_update())


def _create_run(session: Session, event: ReplayEventBody) -> ReplayRun:
    shift = get_shift_data(session, event.machine_id, event.shift_id)
    if shift is None:
        raise ReplayShiftNotFound("Смена для воспроизведения не найдена.")
    first = shift.intervals[0]
    if (
        not isinstance(event, StateChanged)
        or event.occurred_at != first.start
        or event.state != first.state
        or event.record_id != first.record_id
    ):
        raise ReplayConflict("Первым событием должно быть исходное состояние в начале смены.")

    statement = insert(ReplayRun).values(
        run_id=event.run_id,
        machine_id=event.machine_id,
        shift_id=event.shift_id,
        state=event.state,
        state_since=event.occurred_at.isoformat(),
        occurred_at=event.occurred_at.isoformat(),
        cycles=0,
        produced=0,
        downtime_seconds=0.0,
        finished=False,
        last_seq=0,
        last_priority=-1,
    )
    session.execute(statement.on_conflict_do_nothing(index_elements=["run_id"]))
    run = _locked_run(session, event.run_id)
    assert run is not None
    return run


def _downtime_at_transition(run: ReplayRun, at: datetime) -> float:
    if run.state == "STOP":
        return run.downtime_seconds + (at - datetime.fromisoformat(run.state_since)).total_seconds()
    return run.downtime_seconds


def _validate_finish(session: Session, run: ReplayRun, event: ShiftFinished) -> None:
    source = get_shift_data(session, run.machine_id, run.shift_id)
    if event.occurred_at != source.shift.end:
        raise ReplayConflict("Завершение прогона должно совпадать с концом смены.")
    expected_downtime = sum(interval.seconds for interval in source.intervals if interval.state == "STOP")
    if (
        run.last_seq != len(source.cycles) + len(source.intervals)
        or run.cycles != len(source.cycles)
        or run.produced != source.quality.produced
        or run.state != source.intervals[-1].state
        or not isclose(_downtime_at_transition(run, event.occurred_at), expected_downtime, rel_tol=0, abs_tol=1e-6)
    ):
        raise ReplayConflict("Прогон неполон или его итоги расходятся с исходной сменой.")


def _apply_event(run: ReplayRun, event: ReplayEventBody, payload: dict) -> None:
    if isinstance(event, CycleCompleted):
        if run.state != "RUN":
            raise ReplayConflict("Завершение цикла допустимо в состоянии RUN.")
        if run.produced + event.produced > MAX_DB_INTEGER:
            raise ReplayConflict("Выпуск прогона превышает допустимый предел счётчика.")
        run.cycles += 1
        run.produced += event.produced
        return

    run.downtime_seconds = _downtime_at_transition(run, event.occurred_at)
    if isinstance(event, StateChanged):
        run.state = event.state
        run.state_since = payload["occurred_at"]
    else:
        run.finished = True


def accept_event(session: Session, event: ReplayEventBody) -> dict:
    run = _locked_run(session, event.run_id)
    if run is None:
        run = _create_run(session, event)
    if (event.machine_id, event.shift_id) != (run.machine_id, run.shift_id):
        raise ReplayConflict("Событие относится к другой смене.")

    payload = event.model_dump(mode="json")
    # При повторной доставке возвращаем прежний номер события, даже если прогон уже завершён.
    # Так один цикл не увеличит выпуск дважды.
    duplicate = session.get(ReplayEvent, (event.run_id, event.event_id))
    if duplicate is not None:
        if duplicate.payload != payload:
            raise ReplayConflict("Этот event_id уже использован с другим содержимым.")
        return {"accepted": True, "duplicate": True, "seq": duplicate.seq}
    if run.finished:
        raise ReplayConflict("Прогон уже завершён.")
    if run.last_seq >= MAX_DB_INTEGER:
        raise ReplayConflict("Достигнут предел количества событий прогона.")
    current_order = event_order(event)
    if current_order < (datetime.fromisoformat(run.occurred_at), run.last_priority):
        raise ReplayConflict("Нарушен порядок событий.")
    if isinstance(event, ShiftFinished):
        _validate_finish(session, run, event)
    else:
        end = session.scalar(select(ShiftRecord.source["shift"]["end"].as_string()).where(
            ShiftRecord.machine_id == run.machine_id, ShiftRecord.shift_id == run.shift_id,
        ))
        if event.occurred_at > datetime.fromisoformat(end):
            raise ReplayConflict("Событие выходит за границу смены.")

    _apply_event(run, event, payload)
    run.occurred_at = payload["occurred_at"]
    run.last_priority = current_order[1]
    run.last_seq += 1
    session.add(ReplayEvent(run_id=run.run_id, event_id=event.event_id, seq=run.last_seq, payload=payload))
    return {"accepted": True, "duplicate": False, "seq": run.last_seq}


def snapshot(run: ReplayRun) -> dict:
    as_of = utc(run.playback_at) if run.playback_at is not None else None
    downtime = run.downtime_seconds
    if as_of is not None and run.state == "STOP" and not run.finished:
        downtime += max(0.0, (as_of - datetime.fromisoformat(run.state_since)).total_seconds())
    return {
        "run_id": run.run_id,
        "machine_id": run.machine_id,
        "shift_id": run.shift_id,
        "state": run.state,
        "occurred_at": run.occurred_at,
        "cycles": run.cycles,
        "produced": run.produced,
        "downtime_seconds": downtime,
        "finished": run.finished,
        "web_managed": run.web_speed is not None,
        "speed_multiplier": run.speed_multiplier,
        "as_of": as_of.astimezone(datetime.fromisoformat(run.occurred_at).tzinfo).isoformat() if as_of else None,
    }


def latest_run(session: Session, shift: tuple[str, str] | None = None) -> dict | None:
    query = select(ReplayRun)
    if shift is not None:
        machine_id, shift_id = shift
        query = query.where(ReplayRun.machine_id == machine_id, ReplayRun.shift_id == shift_id)
    run = session.scalar(query.order_by(ReplayRun.created_at.desc(), ReplayRun.run_id.desc()).limit(1))
    return snapshot(run) if run is not None else None


def run_updates(session: Session, run_id: str, after: int) -> dict | None:
    run = session.get(ReplayRun, run_id)
    if run is None:
        return None
    events = session.scalars(
        select(ReplayEvent)
        .where(ReplayEvent.run_id == run_id, ReplayEvent.seq > after, ReplayEvent.seq <= run.last_seq)
        .order_by(ReplayEvent.seq)
    )
    diagnostics, pending, cleared = diagnostic_feed(session, run)
    return {
        "snapshot": snapshot(run),
        "events": [{"seq": event.seq, **event.payload} for event in events],
        "next_after": run.last_seq,
        "diagnostics": diagnostics,
        "diagnostics_pending": pending,
        "diagnostics_cleared": cleared,
    }
