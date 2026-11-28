"""Advance browser-started S01 replays from their persisted clock and event cursor."""

import asyncio
import logging
import math
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from oee.data.models import ReplayRun
from oee.data.repository import get_shift_data
from oee.domain.events import ReplayEventBody
from oee.replay.diagnostics import initialize_diagnostics, utc
from oee.replay.repository import ReplayShiftNotFound, accept_event, snapshot
from oee.replay.schedule import INITIAL_DISPLAY_SECONDS, build_events

logger = logging.getLogger(__name__)


def active_web_run():
    return select(ReplayRun).where(
        ReplayRun.machine_id == "TPA-01", ReplayRun.shift_id == "S01",
        ReplayRun.web_speed.is_not(None), ReplayRun.finished.is_(False),
    )


def start_web_replay(session: Session, speed: float) -> dict:
    # Serialize concurrent starts before any progress is visible to a browser.
    shift = get_shift_data(session, "TPA-01", "S01", lock=True)
    if shift is None:
        raise ReplayShiftNotFound("Смена S01 не загружена.")
    run = session.scalar(active_web_run())
    if run is None:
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
