"""Advance browser-started replays from their persisted clock and event cursor."""

import asyncio
import logging
import math
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from oee.data.models import ReplayRun, ShiftRecord
from oee.data.repository import get_shift_data
from oee.domain.shift import MACHINE_ID, SHIFT_ID
from oee.domain.events import ReplayEventBody
from oee.replay.diagnostics import initialize_diagnostics, utc
from oee.replay.repository import ReplayConflict, ReplayShiftNotFound, accept_event, snapshot
from oee.replay.schedule import INITIAL_DISPLAY_SECONDS, build_events

logger = logging.getLogger(__name__)


def active_web_run():
    return select(ReplayRun).where(
        ReplayRun.web_speed.is_not(None), ReplayRun.finished.is_(False),
    )


def first_shift_finished(session: Session) -> bool:
    return session.scalar(select(ReplayRun.run_id).where(
        ReplayRun.machine_id == MACHINE_ID, ReplayRun.shift_id == SHIFT_ID, ReplayRun.finished.is_(True),
    ).limit(1)) is not None


def start_web_replay(session: Session, speed: float, machine_id: str = MACHINE_ID, shift_id: str = SHIFT_ID) -> dict:
    # A common row lock serializes starts even when two tabs request different shifts.
    if session.get(ShiftRecord, (MACHINE_ID, SHIFT_ID), with_for_update=True) is None:
        raise ReplayShiftNotFound("Смена S01 не загружена.")
    run = session.scalar(active_web_run())
    if run is not None:
        if (run.machine_id, run.shift_id) != (machine_id, shift_id):
            raise ReplayConflict(f"Сейчас идёт смена {run.shift_id}. Дождитесь завершения.")
        return snapshot(run)
    if (machine_id, shift_id) != (MACHINE_ID, SHIFT_ID) and not first_shift_finished(session):
        raise ReplayConflict("Сначала завершите демонстрацию S01.")
    shift = get_shift_data(session, machine_id, shift_id)
    if shift is None:
        raise ReplayShiftNotFound("Выбранная смена не загружена.")
    run_id = str(uuid4())
    first = build_events(shift, run_id)[0]
    accept_event(session, first)
    run = session.get(ReplayRun, run_id)
    run.web_speed = speed
    initialize_diagnostics(session, run, shift)
    return snapshot(run)


def configured_speed() -> float:
    try:
        speed = float(os.getenv("REPLAY_SPEED", "240"))
    except ValueError:
        speed = math.nan
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("Ускорение эмулятора должно быть положительным конечным числом.")
    return speed


class ReplayWorker:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.events: list[ReplayEventBody] = []

    def advance(self, now: datetime | None = None) -> None:
        with Session(self.engine) as session, session.begin():
            # Multiple API instances may poll the same run. Only one writes this batch.
            run = session.scalar(active_web_run().with_for_update(skip_locked=True))
            if run is None:
                return
            if not self.events or self.events[0].run_id != run.run_id:
                shift = get_shift_data(session, run.machine_id, run.shift_id)
                self.events = build_events(shift, run.run_id)
            elapsed = ((now or datetime.now(timezone.utc)) - utc(run.created_at)).total_seconds() - INITIAL_DISPLAY_SECONDS
            first, last = self.events[0], self.events[-1]
            seconds = min((last.occurred_at - first.occurred_at).total_seconds(), max(0, elapsed * run.web_speed))
            target = first.occurred_at + timedelta(seconds=seconds)
            # A catch-up batch ends between timestamps, never between a cycle and STOP at the same instant.
            end = min(run.last_seq + 64, len(self.events))
            while end < len(self.events) and self.events[end].occurred_at == self.events[end - 1].occurred_at:
                end += 1
            for event in self.events[run.last_seq:end]:
                if event.occurred_at > target:
                    break
                accept_event(session, event)
            if run.playback_at is not None:
                if end < len(self.events) and self.events[end].occurred_at <= target:
                    target = self.events[end - 1].occurred_at
                run.playback_at = max(utc(run.playback_at), utc(target))

    async def serve(self, stopping: asyncio.Event) -> None:
        while not stopping.is_set():
            try:
                await asyncio.to_thread(self.advance)
            except SQLAlchemyError:
                logger.exception("Не удалось продолжить прогон. Повторяем с сохранённого события.")
            try:
                await asyncio.wait_for(stopping.wait(), timeout=0.25)
            except TimeoutError:
                pass
