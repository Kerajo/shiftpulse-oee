from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, Index, Integer
from sqlalchemy import String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


document_type = JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql")


class ShiftRecord(Base):
    __tablename__ = "shifts"

    machine_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    shift_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    # Семь исходных CSV одной смены хранятся в одном JSON-документе.
    # Из этого снимка можно заново рассчитать показатели и воспроизвести события.
    source: Mapped[dict] = mapped_column(document_type)


class StopReview(Base):
    __tablename__ = "stop_reviews"
    __table_args__ = (
        ForeignKeyConstraint(("machine_id", "shift_id"), ("shifts.machine_id", "shifts.shift_id")),
        CheckConstraint(
            "decision IN ('breakdown', 'changeover', 'material', 'other')",
            name="ck_stop_reviews_decision",
        ),
    )

    machine_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    shift_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    record_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    suggestion: Mapped[dict | None] = mapped_column(document_type)
    decision: Mapped[str | None] = mapped_column(String(20))


class ReplayRun(Base):
    __tablename__ = "replay_runs"
    __table_args__ = (
        ForeignKeyConstraint(("machine_id", "shift_id"), ("shifts.machine_id", "shifts.shift_id")),
        Index("uq_active_web_replay", "machine_id", "shift_id", unique=True,
              postgresql_where=text("web_speed IS NOT NULL AND NOT finished"),
              sqlite_where=text("web_speed IS NOT NULL AND NOT finished")),
    )

    run_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    machine_id: Mapped[str] = mapped_column(String(100))
    shift_id: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(10))
    state_since: Mapped[str] = mapped_column(String(48))
    occurred_at: Mapped[str] = mapped_column(String(48))
    cycles: Mapped[int] = mapped_column(Integer)
    produced: Mapped[int] = mapped_column(Integer)
    downtime_seconds: Mapped[float] = mapped_column(Float)
    finished: Mapped[bool]
    last_seq: Mapped[int] = mapped_column(Integer)
    last_priority: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    web_speed: Mapped[float | None] = mapped_column(Float)
    speed_multiplier: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    clock_origin: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    playback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReplayDiagnostic(Base):
    __tablename__ = "replay_diagnostics"
    __table_args__ = (
        Index("ix_replay_diagnostics_pending", "ready_at",
              postgresql_where=text("completed_at IS NULL"), sqlite_where=text("completed_at IS NULL")),
    )

    run_id: Mapped[str] = mapped_column(ForeignKey("replay_runs.run_id"), primary_key=True)
    stop_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    evidence: Mapped[dict] = mapped_column(document_type)
    ready_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    suggestion: Mapped[dict | None] = mapped_column(document_type)


class ReplayEvent(Base):
    __tablename__ = "replay_events"
    __table_args__ = (UniqueConstraint("run_id", "seq", name="uq_replay_events_run_seq"),)

    run_id: Mapped[str] = mapped_column(ForeignKey("replay_runs.run_id"), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(document_type)
