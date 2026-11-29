from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, computed_field

from oee.domain.shift import CATEGORIES, Category, ShiftProduction, summarize

PLANT_TIMEZONE = timezone(timedelta(hours=5))


def shift_date(start: datetime) -> date:
    return start.astimezone(PLANT_TIMEZONE).date()


class ReportCatalog(BaseModel):
    date_from: date | None
    date_to: date | None
    machine_ids: list[str]


class ReportMetrics(BaseModel):
    # Для станка и периода сначала складываем штуки и секунды всех выбранных смен.
    # Усреднение сменных процентов дало бы короткой и длинной смене одинаковый вес.
    shift_count: int
    stop_count: int
    produced: int
    good: int
    rejected: int
    target_good: int
    run_seconds: float
    downtime_seconds: float
    break_seconds: float
    missing_seconds: float
    observed_planned_seconds: float
    ideal_produced_seconds: float
    ideal_good_seconds: float

    @computed_field
    @property
    def oee(self) -> float | None:
        # В произведении трёх коэффициентов время работы и норматив всего выпуска сокращаются.
        # Остаётся нормативное время годных изделий, делённое на плановое время с известным состоянием станка.
        return self.ideal_good_seconds / self.observed_planned_seconds if self.observed_planned_seconds else None

    @computed_field
    @property
    def plan_ratio(self) -> float | None:
        return self.good / self.target_good if self.target_good else None

    @computed_field
    @property
    def reject_ratio(self) -> float | None:
        return self.rejected / self.produced if self.produced else None

    @computed_field
    @property
    def coverage(self) -> float | None:
        total = self.observed_planned_seconds + self.missing_seconds + self.break_seconds
        return 1 - self.missing_seconds / total if total else None

    @computed_field
    @property
    def performance_loss_seconds(self) -> float:
        return self.run_seconds - self.ideal_produced_seconds

    @computed_field
    @property
    def quality_loss_seconds(self) -> float:
        return self.ideal_produced_seconds - self.ideal_good_seconds


class ReportShift(ReportMetrics):
    machine_id: str
    shift_id: str
    product: str
    start: datetime
    end: datetime


class ReportMachine(ReportMetrics):
    machine_id: str
    products: list[str]


class ReportStop(BaseModel):
    machine_id: str
    shift_id: str
    record_id: str
    start: datetime
    end: datetime
    duration_seconds: float


class ReportReason(BaseModel):
    category: Category | Literal["unclassified"]
    duration_seconds: float
    stops: list[ReportStop]


class ShiftReport(BaseModel):
    available: ReportCatalog
    totals: ReportMetrics
    machines: list[ReportMachine]
    shifts: list[ReportShift]
    reasons: list[ReportReason]


def sum_metrics(rows: list[ReportShift]) -> dict:
    return {name: sum(getattr(row, name) for row in rows) for name in ReportMetrics.model_fields}


def build_report(
    available: ReportCatalog,
    production: list[ShiftProduction],
    decisions: dict[tuple[str, str], dict[str, Category]],
) -> ShiftReport:
    shifts = []
    by_machine = defaultdict(list)
    by_reason = {category: [] for category in CATEGORIES}
    for data in production:
        header = data.shift
        key = (header.machine_id, header.shift_id)
        reviews = {record_id: (None, category) for record_id, category in decisions.get(key, {}).items()}
        summary = summarize(data, reviews)
        # Изделия разных станков могут требовать разного времени.
        # Переводим выпуск каждой смены в секунды по её нормативу до суммирования.
        unit_seconds = header.ideal_cycle_s / header.active_cavities
        row = ReportShift(
            machine_id=header.machine_id, shift_id=header.shift_id, product=header.product,
            start=header.start, end=header.end, shift_count=1, stop_count=len(summary["stops"]),
            produced=summary["produced"], good=summary["good"], rejected=summary["rejected"],
            target_good=header.target_good, run_seconds=summary["run_seconds"], downtime_seconds=summary["downtime_seconds"],
            break_seconds=header.seconds - header.planned_seconds, missing_seconds=summary["missing_seconds"],
            observed_planned_seconds=header.planned_seconds - summary["missing_seconds"],
            ideal_produced_seconds=unit_seconds * summary["produced"], ideal_good_seconds=unit_seconds * summary["good"],
        )
        shifts.append(row)
        by_machine[header.machine_id].append(row)
        for stop in summary["stops"]:
            by_reason[stop["decision"] or "unclassified"].append(
                ReportStop(machine_id=header.machine_id, shift_id=header.shift_id, **stop)
            )

    shifts.sort(key=lambda row: (-shift_date(row.start).toordinal(), row.shift_id, row.machine_id))
    return ShiftReport(
        available=available,
        totals=ReportMetrics(**sum_metrics(shifts)),
        machines=[
            ReportMachine(machine_id=machine, products=sorted({row.product for row in rows}), **sum_metrics(rows))
            for machine, rows in sorted(by_machine.items())
        ],
        shifts=shifts,
        reasons=[
            ReportReason(category=category, duration_seconds=sum(stop.duration_seconds for stop in stops),
                         stops=sorted(stops, key=lambda stop: stop.start))
            for category, stops in by_reason.items()
        ],
    )
