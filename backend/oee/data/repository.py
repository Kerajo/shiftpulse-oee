from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from oee.data.csv_import import load_s01
from oee.data.models import ShiftRecord, StopReview
from oee.domain.shift import Category, ShiftData, ShiftEvidence, ShiftIntervals, ShiftProduction, Suggestion, stop_detail, summarize


def import_s01(session: Session, data_dir: Path) -> dict:
    return store_shift(session, load_s01(data_dir))


def store_shift(session: Session, data: ShiftData) -> dict:
    machine_id, shift_id = data.shift.machine_id, data.shift.shift_id
    source = data.model_dump(mode="json")
    statement = insert(ShiftRecord).values(
        machine_id=machine_id,
        shift_id=shift_id,
        source=source,
    )
    session.execute(statement.on_conflict_do_nothing(index_elements=["machine_id", "shift_id"]))
    record = session.get(ShiftRecord, (machine_id, shift_id), with_for_update=True, populate_existing=True)
    assert record is not None
    if record.source != source:
        # При повторном импорте устаревают подсказки по остановкам с изменившимися записями.
        # Решения мастера сохраняются отдельно.
        _clear_changed_suggestions(session, ShiftData.model_validate(record.source), data)
        record.source = source
    return summarize(data, _read_reviews(session, machine_id, shift_id))


def _clear_changed_suggestions(session: Session, previous: ShiftData, current: ShiftData) -> None:
    current_stops = {
        row.record_id: stop_detail(current, row) for row in current.intervals if row.state == "STOP"
    }
    changed = [
        row.record_id
        for row in previous.intervals
        if row.state == "STOP" and current_stops.get(row.record_id) != stop_detail(previous, row)
    ]
    if changed:
        session.execute(
            update(StopReview)
            .where(
                StopReview.machine_id == current.shift.machine_id,
                StopReview.shift_id == current.shift.shift_id,
                StopReview.record_id.in_(changed),
                StopReview.suggestion.is_not(None),
            )
            .values(suggestion=None)
        )


def get_shift_data(session: Session, machine_id: str, shift_id: str, *, lock: bool = False) -> ShiftData | None:
    record = session.get(ShiftRecord, (machine_id, shift_id), with_for_update=lock, populate_existing=lock)
    return ShiftData.model_validate(record.source) if record is not None else None


def select_source_sections(model: type[BaseModel]):
    # В shifts.source лежат в том числе все циклы смены. Выбираем только разделы для запрошенного экрана.
    return select(*(ShiftRecord.source[name].label(name) for name in model.model_fields))


def _read_sections[T: BaseModel](
    session: Session, machine_id: str, shift_id: str, model: type[T], *, lock: bool = False,
) -> T | None:
    query = select_source_sections(model).where(ShiftRecord.machine_id == machine_id, ShiftRecord.shift_id == shift_id)
    if lock:
        query = query.with_for_update()
    row = session.execute(query).mappings().one_or_none()
    return model.model_validate(row) if row is not None else None


def _read_reviews(session: Session, machine_id: str, shift_id: str) -> dict:
    reviews = session.scalars(
        select(StopReview).where(StopReview.machine_id == machine_id, StopReview.shift_id == shift_id)
    )
    return {review.record_id: (review.suggestion, review.decision) for review in reviews}


def get_shift_summary(session: Session, machine_id: str, shift_id: str) -> dict | None:
    data = _read_sections(session, machine_id, shift_id, ShiftProduction)
    if data is None:
        return None
    return summarize(data, _read_reviews(session, machine_id, shift_id))


def same_evidence(left: dict, right: dict) -> bool:
    return all(left[key] == right[key] for key in ("start", "end", "messages", "notes"))


def get_stop_detail(
    session: Session, machine_id: str, shift_id: str, record_id: str, *, lock: bool = False
) -> dict | None:
    data = _read_sections(session, machine_id, shift_id, ShiftEvidence, lock=lock)
    if data is None:
        return None
    interval = data.find_stop(record_id)
    if interval is None:
        return None
    review = session.get(StopReview, (machine_id, shift_id, record_id))
    if review is None:
        return stop_detail(data, interval)
    return stop_detail(data, interval, review.suggestion, review.decision)


def _save_review(
    session: Session, machine_id: str, shift_id: str, record_id: str, **values
) -> bool:
    data = _read_sections(session, machine_id, shift_id, ShiftIntervals, lock=True)
    if data is None or data.find_stop(record_id) is None:
        return False
    statement = insert(StopReview).values(
        machine_id=machine_id,
        shift_id=shift_id,
        record_id=record_id,
        **values,
    )
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["machine_id", "shift_id", "record_id"],
            set_=values,
        )
    )
    return True


def save_suggestion(
    session: Session, machine_id: str, shift_id: str, record_id: str, suggestion: dict
) -> bool:
    value = Suggestion.model_validate(suggestion).model_dump(mode="json", exclude_unset=True)
    return _save_review(session, machine_id, shift_id, record_id, suggestion=value)


def save_decision(
    session: Session, machine_id: str, shift_id: str, record_id: str, category: Category
) -> bool:
    return _save_review(session, machine_id, shift_id, record_id, decision=category)
