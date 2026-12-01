from typing import Annotated, Literal

from fastapi import Path
from pydantic import BaseModel, Field

from oee.domain.events import CycleCompleted, ShiftFinished, StateChanged
from oee.domain.shift import Category, MachineState, ShiftHeader, SourceTime, Suggestion


MachineId = Annotated[str, Path(examples=["TPA-01"], description="Идентификатор станка.")]
ShiftId = Annotated[str, Path(examples=["S01"], description="Идентификатор смены.")]
StopId = Annotated[str, Path(examples=["S01-D0"], description="Идентификатор интервала STOP.")]


class OperationError(BaseModel):
    detail: str


def error(description: str) -> dict:
    return {"description": description, "model": OperationError}


class DecisionRequest(BaseModel):
    category: Category = Field(examples=["breakdown"], description="Подтверждённая мастером причина.")


class DecisionSaved(BaseModel):
    decision: Category


class TimeInterval(BaseModel):
    record_id: str
    start: SourceTime
    end: SourceTime


class TimelineInterval(TimeInterval):
    state: MachineState
    seconds: float


class StopInterval(TimeInterval):
    duration_seconds: float


class StopSummary(StopInterval):
    category: Category | None = Field(description="Учётная категория простоя. Совпадает с сохранённым решением мастера.")
    suggested_category: Category | None = Field(description="Вероятная причина, если последняя подсказка предложила категорию.")
    decision: Category | None
    needs_clarification: bool = Field(
        default=False, description="Подсказка запросила уточнение, решение мастера ещё ожидается.",
    )


class MachineMessage(BaseModel):
    record_id: str
    time: SourceTime
    message: str


class MasterNote(TimeInterval):
    comment: str


class StopDetail(StopInterval):
    messages: list[MachineMessage]
    notes: list[MasterNote]
    suggestion: Suggestion | None
    decision: Category | None


class CategoryMinutes(BaseModel):
    breakdown: float
    changeover: float
    material: float
    other: float
    unclassified: float = Field(description="Все минуты остановок, для которых мастер ещё не сохранил причину.")


class ShiftSummary(ShiftHeader):
    missing_seconds: float
    coverage: float = Field(description="Доля всей смены с известным состоянием станка.")
    quality_scope: Literal["whole_shift", "observed_cycles_only"]
    run_seconds: float
    downtime_seconds: float
    produced: int
    rejected: int
    good: int
    shortfall: int
    availability: float = Field(description="Доля времени работы в плановом времени.")
    performance: float = Field(description="Идеальное время выпуска, делённое на время работы.")
    quality: float = Field(description="Доля годных деталей во всём выпуске.")
    oee: float = Field(description="Произведение availability, performance и quality.", examples=[0.76])
    intervals: list[TimelineInterval]
    stops: list[StopSummary]
    minutes_by_category: CategoryMinutes


class ShiftChoice(BaseModel):
    machine_id: str = Field(min_length=1, max_length=100)
    shift_id: str = Field(min_length=1, max_length=100)


class ReplaySpeed(BaseModel):
    speed_multiplier: Literal[1, 2]


class StartReplay(ShiftChoice):
    speed_multiplier: Literal[1, 2] = 1


class RunSnapshot(BaseModel):
    run_id: str
    machine_id: str
    shift_id: str
    state: MachineState
    occurred_at: SourceTime
    cycles: int
    produced: int
    downtime_seconds: float
    finished: bool
    web_managed: bool = Field(description="Прогон запущен кнопкой и воспроизводится сервером.")
    speed_multiplier: Literal[1, 2] = Field(description="Множитель относительно обычной скорости демонстрации.")
    as_of: SourceTime | None = Field(default=None, description="Текущее время на часах нового веб-прогона, включая простой.")


class RecordedState(StateChanged):
    seq: int


class RecordedCycle(CycleCompleted):
    seq: int


class RecordedFinish(ShiftFinished):
    seq: int


class DiagnosticEntry(BaseModel):
    id: str
    stop_id: str
    type: Literal["machine_message", "master_note", "analysis_started", "analysis_result"]
    occurred_at: SourceTime = Field(description="Время появления записи по часам демонстрационной смены.")
    text: str
    suggestion: Suggestion | None = None


class RunUpdates(BaseModel):
    diagnostics_cleared: bool = Field(default=False, description="В прогоне есть разборы с очищенным результатом.")
    snapshot: RunSnapshot
    events: list[Annotated[RecordedState | RecordedCycle | RecordedFinish, Field(discriminator="type")]]
    next_after: int = Field(description="Курсор для следующего запроса.")
    diagnostics: list[DiagnosticEntry] = Field(default_factory=list, description="Полный список диагностических записей, доступных к as_of.")
    diagnostics_pending: bool = Field(default=False, description="После конца смены продолжайте опрос, пока разбор не завершён.")


class EventReceipt(BaseModel):
    accepted: Literal[True]
    duplicate: bool = Field(description="Событие с таким содержимым уже было принято.")
    seq: int


class ApiAlive(BaseModel):
    status: Literal["alive"]


class ApiReady(BaseModel):
    status: Literal["ready"]
