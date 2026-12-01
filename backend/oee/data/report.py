from collections import defaultdict
from datetime import date
from itertools import batched

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from oee.data.models import ShiftRecord, StopReview
from oee.data.repository import select_source_sections
from oee.domain.report import ReportCatalog, ShiftReport, build_report, shift_date
from oee.domain.shift import ShiftProduction, parse_time


def get_shift_report(session: Session, date_from: date | None, date_to: date | None, machine_id: str | None) -> ShiftReport:
    catalog = session.execute(select(ShiftRecord.machine_id, ShiftRecord.shift_id, ShiftRecord.source["shift"]["start"].as_string()))
    machines = set()
    dates = set()
    keys = []
    for machine, shift_id, start in catalog:
        day = shift_date(parse_time(start))
        machines.add(machine)
        dates.add(day)
        if (not machine_id or machine_id == machine) and (date_from is None or day >= date_from) and (date_to is None or day <= date_to):
            keys.append((machine, shift_id))
    available = ReportCatalog(date_from=min(dates, default=None), date_to=max(dates, default=None), machine_ids=sorted(machines))

    production = []
    decisions = defaultdict(dict)
    # Для показателей достаточно разделов shift, intervals и quality из shifts.source.
    # Из stop_reviews берём только подтверждённые причины для разбивки простоя.
    sections = select_source_sections(ShiftProduction)
    reviews = select(StopReview.machine_id, StopReview.shift_id, StopReview.record_id, StopReview.decision).where(
        StopReview.decision.is_not(None)
    )
    for batch in batched(keys, 400):
        detail_query = sections.where(tuple_(ShiftRecord.machine_id, ShiftRecord.shift_id).in_(batch))
        production.extend(ShiftProduction.model_validate(row) for row in session.execute(detail_query).mappings())
        decisions_query = reviews.where(tuple_(StopReview.machine_id, StopReview.shift_id).in_(batch))
        for machine, shift_id, record_id, category in session.execute(decisions_query):
            decisions[(machine, shift_id)][record_id] = category
    return build_report(available, production, decisions)
