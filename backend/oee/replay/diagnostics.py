"""Reveal the sources on the replay clock and classify each stop once per new web run."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from oee.classifier import classify_stop
from oee.data.models import ReplayDiagnostic, ReplayRun
from oee.data.repository import get_stop_detail, same_evidence
from oee.domain.shift import ShiftData, Suggestion, stop_detail

logger = logging.getLogger(__name__)
CLAIM_TIMEOUT = timedelta(minutes=2)


def utc(value: datetime) -> datetime:
    # SQLite, used by the test suite, returns UTC columns without their offset.
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def initialize_diagnostics(session: Session, run: ReplayRun, shift: ShiftData) -> None:
    run.playback_at = utc(shift.shift.start)
    for interval in shift.intervals:
        if interval.state != "STOP":
            continue
        evidence = stop_detail(shift, interval)
        # По сценарию заметка мастера появляется в конце её интервала.
        # Запись, закрытую уже после смены, участники этого прогона ещё не видят.
        evidence["notes"] = [n for n in evidence["notes"] if datetime.fromisoformat(n["end"]) <= shift.shift.end]
        received = [datetime.fromisoformat(row["time"]) for row in evidence["messages"]]
        received.extend(datetime.fromisoformat(row["end"]) for row in evidence["notes"])
        if not evidence["messages"] or not evidence["notes"]:
            # До конца остановки ещё может поступить недостающая запись.
            received.append(interval.end)
        session.add(ReplayDiagnostic(run_id=run.run_id, stop_id=interval.record_id, evidence=evidence,
                                     ready_at=utc(max(received))))


def restore_cleared_diagnostics(session: Session, run: ReplayRun) -> None:
    jobs = select(ReplayDiagnostic).where(
        ReplayDiagnostic.run_id == run.run_id, ReplayDiagnostic.completed_at.is_not(None),
        ReplayDiagnostic.suggestion.is_(None),
    ).order_by(ReplayDiagnostic.stop_id).with_for_update()
    for job in session.scalars(jobs):
        detail = get_stop_detail(session, run.machine_id, run.shift_id, job.stop_id)
        suggestion = detail and detail["suggestion"]
        if suggestion and suggestion.get("status") == "ok" and same_evidence(detail, job.evidence):
            job.suggestion = suggestion
        else:
            # Сбрасываем отметки обработки, чтобы фоновый разбор прочитал исходные записи именно этого прогона.
            job.completed_at = None
            job.claimed_at = None


def diagnostic_feed(session: Session, run: ReplayRun) -> tuple[list[dict], bool, bool]:
    if run.playback_at is None:
        return [], False, False
    through = utc(run.playback_at)
    entries = []
    pending = False
    cleared = False
    jobs = session.scalars(select(ReplayDiagnostic).where(ReplayDiagnostic.run_id == run.run_id))
    zone = datetime.fromisoformat(run.occurred_at).tzinfo
    for job in jobs:
        pending |= job.completed_at is None or utc(job.completed_at) > through
        stop = job.evidence
        for kind, source, time_key, text_key in (
            ("machine_message", "messages", "time", "message"), ("master_note", "notes", "end", "comment"),
        ):
            for row in stop[source]:
                if datetime.fromisoformat(row[time_key]) <= through:
                    entries.append({"id": f"{job.stop_id}:{kind}:{row['record_id']}", "stop_id": job.stop_id,
                                    "type": kind, "occurred_at": row[time_key], "text": row[text_key]})
        if job.completed_at is not None and job.suggestion is None:
            cleared = True
            continue
        ready_at = utc(job.ready_at)
        if ready_at <= through:
            entries.append({"id": f"{job.stop_id}:analysis_started", "stop_id": job.stop_id, "type": "analysis_started",
                            "occurred_at": ready_at.astimezone(zone).isoformat(), "text": "Записи переданы на разбор."})
        if job.completed_at is not None and utc(job.completed_at) <= through:
            entries.append({"id": f"{job.stop_id}:analysis_result", "stop_id": job.stop_id, "type": "analysis_result",
                            "occurred_at": utc(job.completed_at).astimezone(zone).isoformat(),
                            "text": job.suggestion["explanation"], "suggestion": job.suggestion})
    order = {"machine_message": 0, "master_note": 1, "analysis_started": 2, "analysis_result": 3}
    entries.sort(key=lambda row: (datetime.fromisoformat(row["occurred_at"]), order[row["type"]], row["id"]))
    return entries, pending, cleared


def _unavailable() -> Suggestion:
    return Suggestion(status="error", category=None, needs_clarification=False,
                      explanation="Не удалось получить результат разбора. Причину можно уточнить вручную.")


class DiagnosticWorker:
    def __init__(self, engine: Engine):
        self.engine = engine

    def advance(self) -> None:
        now = datetime.now(timezone.utc)
        with Session(self.engine) as session, session.begin():
            statement = (
                select(ReplayDiagnostic, ReplayRun.playback_at)
                .join(ReplayRun, ReplayRun.run_id == ReplayDiagnostic.run_id)
                .where(ReplayDiagnostic.completed_at.is_(None), ReplayDiagnostic.ready_at <= ReplayRun.playback_at,
                       or_(ReplayDiagnostic.claimed_at.is_(None), ReplayDiagnostic.claimed_at < now - CLAIM_TIMEOUT))
                .order_by(ReplayRun.created_at, ReplayDiagnostic.ready_at, ReplayDiagnostic.stop_id)
                .limit(1).with_for_update(of=ReplayDiagnostic, skip_locked=True)
            )
            row = session.execute(statement).first()
            if row is None:
                return
            job, playback_at = row
            if job.claimed_at is not None:
                # Предыдущий процесс мог успеть отправить запрос провайдеру.
                # Повторная отправка могла бы привести к двойной оплате.
                job.suggestion = _unavailable().model_dump(mode="json")
                job.completed_at = playback_at
                return
            job.claimed_at = now
            key = (job.run_id, job.stop_id)
            evidence = job.evidence

        # Пока модель отвечает, транзакция закрыта и обработчик событий станка продолжает прогон.
        try:
            suggestion = classify_stop(evidence)
            if suggestion.status == "error":
                suggestion = _unavailable()
        except Exception:
            logger.exception("Сбой при разборе остановки прогона")
            suggestion = _unavailable()

        with Session(self.engine) as session, session.begin():
            job = session.get(ReplayDiagnostic, key, with_for_update=True)
            if job is not None and job.completed_at is None:
                job.completed_at = session.get(ReplayRun, job.run_id).playback_at
                job.suggestion = suggestion.model_dump(mode="json")

    async def serve(self, stopping: asyncio.Event) -> None:
        while not stopping.is_set():
            try:
                await asyncio.to_thread(self.advance)
            except SQLAlchemyError:
                logger.exception("Не удалось обновить разбор остановок")
            try:
                await asyncio.wait_for(stopping.wait(), timeout=0.5)
            except TimeoutError:
                pass
