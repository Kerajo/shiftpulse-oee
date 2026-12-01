from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, model_validator

MACHINE_ID = "TPA-01"
SHIFT_ID = "S01"

Category = Literal["breakdown", "changeover", "material", "other"]
MachineState = Literal["RUN", "STOP", "BREAK", "NO_SIGNAL"]
CATEGORIES = ("breakdown", "changeover", "material", "other", "unclassified")
NonEmptyText = Annotated[str, Field(min_length=1)]
PositiveInteger = Annotated[int, Field(gt=0)]
NonnegativeInteger = Annotated[int, Field(ge=0)]


def parse_time(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("ожидается ISO 8601 с часовым смещением")
    return value


SourceTime = Annotated[datetime, BeforeValidator(parse_time)]


class ShiftRow(BaseModel):
    machine_id: NonEmptyText
    shift_id: NonEmptyText


class TimeRange(ShiftRow):
    start: SourceTime
    end: SourceTime

    @model_validator(mode="after")
    def check_range(self):
        if self.end <= self.start:
            raise ValueError("end должен быть позже start")
        return self

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


class ShiftHeader(TimeRange):
    product: NonEmptyText
    planned_seconds: PositiveInteger
    ideal_cycle_s: PositiveInteger
    active_cavities: PositiveInteger
    target_good: NonnegativeInteger


class Interval(TimeRange):
    record_id: NonEmptyText
    state: MachineState


class Cycle(ShiftRow):
    cycle_no: PositiveInteger
    end: SourceTime
    duration_s: PositiveInteger
    produced: NonnegativeInteger


class Message(ShiftRow):
    record_id: NonEmptyText
    time: SourceTime
    message: NonEmptyText


class Note(TimeRange):
    record_id: NonEmptyText
    comment: NonEmptyText


class Quality(ShiftRow):
    scope: Literal["whole_shift", "observed_cycles_only"]
    produced: NonnegativeInteger
    rejected: NonnegativeInteger

    @model_validator(mode="after")
    def check_rejected(self):
        if self.rejected > self.produced:
            raise ValueError("rejected не может превышать produced")
        return self


class ShiftIntervals(BaseModel):
    intervals: list[Interval]

    def find_stop(self, record_id: str) -> Interval | None:
        return next((row for row in self.intervals if row.record_id == record_id and row.state == "STOP"), None)


class ShiftProduction(ShiftIntervals):
    shift: ShiftHeader
    quality: Quality


class ShiftEvidence(ShiftIntervals):
    messages: list[Message]
    notes: list[Note]


class ShiftData(ShiftProduction, ShiftEvidence):
    cycles: list[Cycle]
    planned_breaks: list[TimeRange]


class Suggestion(BaseModel):
    category: Category | None
    explanation: str
    needs_clarification: bool
    status: Literal["ok", "error"]
    provider: Literal["openai", "ollama", "local"] | None = Field(
        default=None, description="Провайдер, от которого получена проверенная подсказка.",
    )
    model: str | None = Field(default=None, description="Идентификатор модели, сформировавшей подсказку.")


def stop_detail(
    data: ShiftEvidence,
    interval: Interval,
    suggestion: dict | None = None,
    decision: Category | None = None,
) -> dict:
    # Сообщение на правой границе относится уже к следующему интервалу.
    # Заметка мастера может охватывать часть остановки.
    messages = (
        message.model_dump(mode="json", include={"record_id", "time", "message"})
        for message in data.messages
        if interval.start <= message.time < interval.end
    )
    notes = (
        note.model_dump(mode="json", include={"record_id", "start", "end", "comment"})
        for note in data.notes
        if note.start < interval.end and interval.start < note.end
    )
    return {
        **interval.model_dump(mode="json", include={"record_id", "start", "end"}),
        "duration_seconds": interval.seconds,
        "messages": list(messages),
        "notes": list(notes),
        "suggestion": suggestion,
        "decision": decision,
    }


def summarize(data: ShiftProduction, reviews: dict[str, tuple[dict | None, Category | None]]) -> dict:
    run_seconds = sum(interval.seconds for interval in data.intervals if interval.state == "RUN")
    downtime_seconds = sum(interval.seconds for interval in data.intervals if interval.state == "STOP")
    good = data.quality.produced - data.quality.rejected
    missing_seconds = sum(row.seconds for row in data.intervals if row.state == "NO_SIGNAL")
    # План из shifts.source уже исключает перерывы.
    # При потере связи состояние станка неизвестно, поэтому это время исключаем из знаменателя доступности.
    observed_planned = data.shift.planned_seconds - missing_seconds
    availability = run_seconds / observed_planned if observed_planned else 0.0
    # Норматив задан на цикл; за цикл форма выпускает по одному изделию на каждое активное гнездо.
    ideal_seconds = data.quality.produced * data.shift.ideal_cycle_s / data.shift.active_cavities
    performance = ideal_seconds / run_seconds if run_seconds else 0.0
    quality = good / data.quality.produced if data.quality.produced else 0.0

    minutes = dict.fromkeys(CATEGORIES, 0.0)
    stops = []
    for interval in data.intervals:
        if interval.state != "STOP":
            continue
        suggestion, decision = reviews.get(interval.record_id, (None, None))
        proposal = suggestion if suggestion and suggestion.get("status") == "ok" else {}
        clarification_requested = bool(proposal.get("needs_clarification"))
        # Минуты переходят из «На разборе» в категорию только по решению мастера (stop_reviews.decision).
        minutes[decision or "unclassified"] += interval.seconds / 60
        stops.append(
            {
                **interval.model_dump(mode="json", include={"record_id", "start", "end"}),
                "duration_seconds": interval.seconds,
                "category": decision,
                "suggested_category": None if clarification_requested else proposal.get("category"),
                "needs_clarification": decision is None and clarification_requested,
                "decision": decision,
            }
        )

    return {
        **data.shift.model_dump(mode="json"),
        "missing_seconds": missing_seconds,
        "coverage": 1 - missing_seconds / data.shift.seconds,
        "quality_scope": data.quality.scope,
        "run_seconds": run_seconds,
        "downtime_seconds": downtime_seconds,
        "produced": data.quality.produced,
        "rejected": data.quality.rejected,
        "good": good,
        "shortfall": data.shift.target_good - good,
        "availability": availability,
        "performance": performance,
        "quality": quality,
        "oee": availability * performance * quality,
        "intervals": [
            {
                **interval.model_dump(mode="json", include={"record_id", "start", "end", "state"}),
                "seconds": interval.seconds,
            }
            for interval in data.intervals
        ],
        "stops": stops,
        "minutes_by_category": minutes,
    }
