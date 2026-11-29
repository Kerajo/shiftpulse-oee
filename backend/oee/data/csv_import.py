import csv
from bisect import bisect_left
from collections import Counter
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError

from oee.domain.shift import (
    MACHINE_ID,
    SHIFT_ID,
    Cycle,
    Interval,
    Message,
    Note,
    Quality,
    ShiftData,
    ShiftHeader,
    ShiftRow,
    TimeRange,
)


class DataImportError(ValueError):
    pass


Row = TypeVar("Row", bound=ShiftRow)


def read_rows(path: Path, record_type: type[Row], key: tuple[str, str] | None = None) -> list[Row]:
    rows = []
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)
            fieldnames = reader.fieldnames or []
            missing = set(record_type.model_fields) - set(fieldnames)
            if missing:
                raise DataImportError(f"{path.name}: отсутствуют поля {', '.join(sorted(missing))}")
            if len(set(fieldnames)) != len(fieldnames):
                raise DataImportError(f"{path.name}: повторяющееся имя поля")
            for row in reader:
                if None in row:
                    raise DataImportError(f"{path.name}, строка {reader.line_num}: лишние поля")
                if key and (row.get("machine_id"), row.get("shift_id")) != key:
                    continue
                try:
                    record = record_type.model_validate(row)
                except ValidationError as exc:
                    issue = exc.errors(include_input=False, include_context=False)[0]
                    field = ".".join(map(str, issue["loc"])) or "проверка записи"
                    message = issue["msg"]
                    raise DataImportError(
                        f"{path.name}, строка {reader.line_num}, {field}: {message}"
                    ) from exc
                rows.append(record)
    except FileNotFoundError as exc:
        raise DataImportError(f"{path.name}: файл не найден") from exc
    except (OSError, UnicodeError, csv.Error) as exc:
        raise DataImportError(f"{path.name}: не удалось прочитать CSV. {exc}") from exc
    return rows


def read_one(path: Path, record_type: type[Row], key: tuple[str, str]) -> Row:
    rows = read_rows(path, record_type, key)
    if len(rows) != 1:
        raise DataImportError(f"{path.name}: ожидается одна строка для {key[0]}/{key[1]}")
    return rows[0]


def check_ids(filename: str, ids: list[str | int]) -> None:
    duplicate = next((value for value, count in Counter(ids).items() if count > 1), None)
    if duplicate is not None:
        raise DataImportError(f"{filename}: повторяется идентификатор {duplicate}")


def load_s01(data_dir: Path) -> ShiftData:
    return load_shift(data_dir, read_one(data_dir / "shifts.csv", ShiftHeader, (MACHINE_ID, SHIFT_ID)))


def load_shift(data_dir: Path, shift: ShiftHeader) -> ShiftData:
    key = (shift.machine_id, shift.shift_id)
    quality = read_one(data_dir / "quality.csv", Quality, key)
    intervals = sorted(read_rows(data_dir / "states.csv", Interval, key), key=lambda row: row.start)
    cycles = sorted(read_rows(data_dir / "cycles.csv", Cycle, key), key=lambda row: (row.end, row.cycle_no))
    messages = sorted(read_rows(data_dir / "messages.csv", Message, key), key=lambda row: row.time)
    notes = sorted(read_rows(data_dir / "notes.csv", Note, key), key=lambda row: row.start)
    planned_breaks = sorted(read_rows(data_dir / "planned_breaks.csv", TimeRange, key), key=lambda row: row.start)

    check_ids("states.csv", [row.record_id for row in intervals])
    check_ids("cycles.csv", [row.cycle_no for row in cycles])
    check_ids("messages.csv", [row.record_id for row in messages])
    check_ids("notes.csv", [row.record_id for row in notes])
    if not intervals or intervals[0].start != shift.start or intervals[-1].end != shift.end:
        raise DataImportError("states.csv: интервалы должны покрывать смену")
    if any(left.end != right.start for left, right in zip(intervals, intervals[1:])):
        raise DataImportError("states.csv: найден разрыв или пересечение интервалов")
    if [(row.start, row.end) for row in intervals if row.state == "BREAK"] != [
        (row.start, row.end) for row in planned_breaks
    ]:
        raise DataImportError("planned_breaks.csv: расписание расходится с интервалами BREAK")
    if shift.seconds - sum(row.seconds for row in planned_breaks) != shift.planned_seconds:
        raise DataImportError("shifts.csv: planned_seconds расходится с длительностью смены и перерывов")
    interval_ends = [interval.end for interval in intervals]
    for cycle in cycles:
        if not shift.start < cycle.end <= shift.end:
            raise DataImportError(f"cycles.csv, cycle_no={cycle.cycle_no}: end за границей смены")
        # Цикл, закончившийся в момент перехода из RUN в STOP, относится к интервалу работы.
        interval = intervals[bisect_left(interval_ends, cycle.end)]
        if interval.state != "RUN":
            raise DataImportError(f"cycles.csv, cycle_no={cycle.cycle_no}: end приходится на {interval.state}")
    if sum(row.produced for row in cycles) != quality.produced:
        raise DataImportError("cycles.csv: сумма поля produced расходится со сводкой quality.csv")

    return ShiftData(
        shift=shift,
        intervals=intervals,
        cycles=cycles,
        messages=messages,
        notes=notes,
        quality=quality,
        planned_breaks=planned_breaks,
    )
