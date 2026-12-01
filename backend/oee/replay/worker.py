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
from oee.replay.repository import ReplayShiftNotFound, accept_event, snapshot
from oee.replay.schedule import INITIAL_DISPLAY_SECONDS, build_events

logger = logging.getLogger(__name__)


def active_web_run():
    return select(ReplayRun).where(
        ReplayRun.web_speed.is_not(None), ReplayRun.finished.is_(False),
    )


def start_web_replay(session: Session, speed: float, machine_id: str = MACHINE_ID, shift_id: str = SHIFT_ID,
                     speed_multiplier: int = 1) -> dict:
    # Блокируем строку смены до поиска активного прогона: два одновременных нажатия должны вернуть один run_id.
    if session.get(ShiftRecord, (machine_id, shift_id), with_for_update=True) is None:
        raise ReplayShiftNotFound("Выбранная смена не загружена.")
    run = session.scalar(active_web_run().where(ReplayRun.machine_id == machine_id, ReplayRun.shift_id == shift_id))
    if run is not None:
        return snapshot(run)
    shift = get_shift_data(session, machine_id, shift_id)
    if shift is None:
        raise ReplayShiftNotFound("Выбранная смена не загружена.")
    run_id = str(uuid4())
    first = build_events(shift, run_id)[0]
    accept_event(session, first)
    run = session.get(ReplayRun, run_id)
    run.web_speed = speed
    run.speed_multiplier = speed_multiplier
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


def clock_origin(run: ReplayRun) -> datetime:
    if run.clock_origin is not None:
        return utc(run.clock_origin)
    return utc(run.created_at) + timedelta(seconds=INITIAL_DISPLAY_SECONDS)


def set_replay_speed(run: ReplayRun, multiplier: int, now: datetime) -> None:
    if run.speed_multiplier == multiplier:
        return
    origin = clock_origin(run)
    if now > origin:
        # Сдвигаем начало отсчёта так, чтобы в момент переключения часы смены показывали прежнее время.
        run.clock_origin = now - (now - origin) * (run.speed_multiplier / multiplier)
    run.speed_multiplier = multiplier


class ReplayWorker:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.schedules: dict[str, list[ReplayEventBody]] = {}

    def advance(self, now: datetime | None = None) -> None:
        with Session(self.engine) as session, session.begin():
            runs = session.scalars(active_web_run().order_by(ReplayRun.run_id).with_for_update(skip_locked=True)).all()
            self.schedules = {r.run_id: self.schedules[r.run_id] for r in runs if r.run_id in self.schedules}
            for run in runs:
                if run.run_id not in self.schedules:
                    shift = get_shift_data(session, run.machine_id, run.shift_id)
                    self.schedules[run.run_id] = build_events(shift, run.run_id)
                self._advance_run(session, run, self.schedules[run.run_id], now or datetime.now(timezone.utc))

    def _advance_run(self, session: Session, run: ReplayRun, events: list[ReplayEventBody], now: datetime) -> None:
        elapsed = (now - clock_origin(run)).total_seconds()
        first, last = events[0], events[-1]
        seconds = min((last.occurred_at - first.occurred_at).total_seconds(), max(0, elapsed * run.web_speed * run.speed_multiplier))
        target = first.occurred_at + timedelta(seconds=seconds)
        # Цикл и остановку с одной меткой времени публикуем вместе, даже если для этого надо увеличить пакет.
        end = min(run.last_seq + 64, len(events))
        while end < len(events) and events[end].occurred_at == events[end - 1].occurred_at:
            end += 1
        for event in events[run.last_seq:end]:
            if event.occurred_at > target:
                break
            accept_event(session, event)
        if run.playback_at is not None:
            if end < len(events) and events[end].occurred_at <= target:
                target = events[end - 1].occurred_at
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
