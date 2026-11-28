from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from oee.data.csv_import import DataImportError, load_s01
from oee.data.models import Base, ReplayRun
from oee.data.repository import get_stop_detail, import_s01, save_decision, save_suggestion
from oee.domain.shift import stop_detail, summarize
from oee.replay.repository import ReplayConflict, accept_event, run_updates
from oee.replay.schedule import build_events
from oee.replay.worker import ReplayWorker, start_web_replay

DAY = "2026-11-01"


def stamp(time: str) -> str:
    return f"{DAY}T{time}:00+05:00"


@pytest.fixture
def s01_dir(tmp_path: Path) -> Path:
    common_header = "machine_id,shift_id,"
    prefix = "TPA-01,S01,"
    files = {
        "shifts.csv": (
            "product,start,end,planned_seconds,ideal_cycle_s,active_cavities,target_good",
            [f"Корпус,{stamp('08:00')},{stamp('09:00')},3000,30,2,5"],
        ),
        "states.csv": (
            "record_id,start,end,state",
            [
                f"R0,{stamp('08:00')},{stamp('08:10')},RUN",
                f"D0,{stamp('08:10')},{stamp('08:20')},STOP",
                f"R1,{stamp('08:20')},{stamp('08:30')},RUN",
                f"B0,{stamp('08:30')},{stamp('08:40')},BREAK",
                f"R2,{stamp('08:40')},{stamp('09:00')},RUN",
            ],
        ),
        "cycles.csv": (
            "cycle_no,end,duration_s,produced",
            [f"2,{stamp('09:00')},30,2", f"1,{stamp('08:10')},30,2"],
        ),
        "messages.csv": (
            "record_id,time,message",
            [
                f"A0,{stamp('08:10')},Зафиксировано падение давления в контуре",
                f"A1,{stamp('08:20')},Станок запущен",
            ],
        ),
        "notes.csv": (
            "record_id,start,end,comment",
            [
                f'N0,{stamp("08:09")},{stamp("08:11")},"Течь, требуется ремонт."',
                f"N1,{stamp('08:03')},{stamp('08:10')},Подготовка к остановке.",
            ],
        ),
        "quality.csv": ("scope,produced,rejected", ["whole_shift,4,1"]),
        "planned_breaks.csv": ("start,end", [f"{stamp('08:30')},{stamp('08:40')}"]),
    }
    for name, (header, rows) in files.items():
        contents = [common_header + header, *(prefix + row for row in rows)]
        (tmp_path / name).write_text("\n".join(contents) + "\n", encoding="utf-8-sig")
    return tmp_path


def test_calculation_keeps_reviews_out_of_oee_and_maps_reasons(s01_dir: Path) -> None:
    data = load_s01(s01_dir)
    suggestion = {
        "category": "breakdown",
        "explanation": "Падение давления и течь.",
        "needs_clarification": False,
        "status": "ok",
    }
    result = summarize(data, {"D0": (suggestion, "other")})
    assert result["planned_seconds"] == 3000
    assert result["run_seconds"] == 2400
    assert result["downtime_seconds"] == 600
    assert (result["produced"], result["rejected"], result["good"], result["shortfall"]) == (4, 1, 3, 2)
    assert result["availability"] == pytest.approx(0.8)
    assert result["performance"] == pytest.approx(0.025)
    assert result["quality"] == pytest.approx(0.75)
    assert result["oee"] == pytest.approx(0.015)
    assert result["minutes_by_category"] == dict(
        breakdown=0, changeover=0, material=0, other=10, unclassified=0
    )
    assert result["stops"][0]["suggested_category"] == "breakdown"


def test_stop_keeps_sources_and_excludes_touching_endpoints(s01_dir: Path) -> None:
    data = load_s01(s01_dir)
    detail = stop_detail(data, data.intervals[1])
    assert detail["duration_seconds"] == 600
    assert [record["record_id"] for record in detail["messages"]] == ["A0"]
    assert [record["record_id"] for record in detail["notes"]] == ["N0"]
    assert detail["notes"][0]["comment"] == "Течь, требуется ремонт."
    assert detail["start"] == stamp("08:10")


@pytest.mark.parametrize(
    ("suggestion", "decision", "suggested_category", "needs_clarification"),
    [
        (None, None, None, False),
        ({"status": "ok", "category": "breakdown", "needs_clarification": False}, None, "breakdown", False),
        ({"status": "ok", "category": None, "needs_clarification": True}, None, None, True),
        ({"status": "error", "category": None, "needs_clarification": False}, None, None, False),
        ({"status": "ok", "category": "breakdown", "needs_clarification": False}, "breakdown", "breakdown", False),
        ({"status": "ok", "category": "breakdown", "needs_clarification": False}, "material", "breakdown", False),
        ({"status": "ok", "category": None, "needs_clarification": True}, "material", None, False),
        ({"status": "error", "category": None, "needs_clarification": False}, "material", None, False),
    ],
)
def test_only_master_decisions_allocate_downtime(s01_dir, suggestion, decision, suggested_category, needs_clarification):
    summary = summarize(load_s01(s01_dir), {"D0": (suggestion, decision)})
    stop, = summary["stops"]
    assert stop["decision"] == stop["category"] == decision
    assert stop["suggested_category"] == suggested_category
    assert stop["needs_clarification"] is needs_clarification
    minutes = summary["minutes_by_category"]
    assert minutes[decision or "unclassified"] == 10
    assert sum(minutes.values()) == summary["downtime_seconds"] / 60 == 10
    assert summary["oee"] == pytest.approx(0.015)


def test_import_reports_missing_field(s01_dir: Path) -> None:
    path = s01_dir / "quality.csv"
    path.write_text("machine_id,shift_id,scope,produced\n", encoding="utf-8-sig")
    with pytest.raises(DataImportError, match=r"quality\.csv.*rejected"):
        load_s01(s01_dir)


def test_schedule_orders_cycle_before_stop_and_finish(s01_dir: Path) -> None:
    data = load_s01(s01_dir)
    events = build_events(data, "run-a")
    assert [event.event_id for event in events] == [
        "state:R0", "cycle:1", "state:D0", "state:R1", "state:B0", "state:R2", "cycle:2", "shift:finished"
    ]
    repeat = build_events(data, "run-b")
    assert [event.event_id for event in repeat] == [event.event_id for event in events]
    assert {event.run_id for event in repeat} == {"run-b"}


def test_reimport_preserves_decision_and_suggestion_after_database_reopen(s01_dir: Path) -> None:
    url = URL.create("sqlite+pysqlite", database=str(s01_dir / "test.db"))
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    suggestion = {
        "category": "breakdown",
        "explanation": "Падение давления и течь.",
        "needs_clarification": False,
        "status": "ok",
    }
    try:
        with Session(engine) as session:
            import_s01(session, s01_dir)
            assert save_decision(session, "TPA-01", "S01", "D0", "other")
            assert save_suggestion(session, "TPA-01", "S01", "D0", suggestion)
            session.commit()

        engine.dispose()
        with Session(engine) as session:
            result = import_s01(session, s01_dir)
            session.commit()
            assert result["minutes_by_category"]["other"] == 10
            detail = get_stop_detail(session, "TPA-01", "S01", "D0")
            assert detail["decision"] == "other"
            assert detail["suggestion"] == suggestion

        notes = s01_dir / "notes.csv"
        notes.write_text(
            notes.read_text(encoding="utf-8-sig").replace(
                "Течь, требуется ремонт.", "Шла плановая смена формы, аварии не было."
            ),
            encoding="utf-8-sig",
        )
        with Session(engine) as session:
            import_s01(session, s01_dir)
            session.commit()
            detail = get_stop_detail(session, "TPA-01", "S01", "D0")
            assert detail["decision"] == "other"
            assert detail["suggestion"] is None
    finally:
        engine.dispose()


def test_web_replay_reuses_active_run_and_resumes_from_saved_cursor(s01_dir: Path) -> None:
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        import_s01(session, s01_dir)
        start = start_web_replay(session, 60)
        assert start["web_managed"] and start["cycles"] == 0 and not start["finished"]
    run_id = start["run_id"]
    with Session(engine) as session, session.begin():
        assert start_web_replay(session, 120)["run_id"] == run_id
        # 11 s of playback at x60 reaches the first cycle and the STOP event.
        session.get(ReplayRun, run_id).created_at = datetime.now(timezone.utc) - timedelta(seconds=12)
    ReplayWorker(engine).advance()
    with Session(engine) as session, session.begin():
        partial = run_updates(session, run_id, 0)
        assert partial["snapshot"]["cycles"] == 1 and partial["snapshot"]["state"] == "STOP"
        assert partial["next_after"] == 3
        session.get(ReplayRun, run_id).created_at -= timedelta(hours=1)
    ReplayWorker(engine).advance()  # New worker, simulating a process restart.
    with Session(engine) as session, session.begin():
        remaining = run_updates(session, run_id, partial["next_after"])
        assert remaining["snapshot"]["finished"] and remaining["snapshot"]["produced"] == 4
        assert remaining["snapshot"]["downtime_seconds"] == 600
        assert remaining["next_after"] == 8
        assert start_web_replay(session, 60)["run_id"] != run_id
    engine.dispose()


def test_replay_cursor_retry_and_new_run_have_consistent_counters(s01_dir: Path) -> None:
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    try:
        events = build_events(load_s01(s01_dir), "replay-a")
        with Session(engine) as session:
            import_s01(session, s01_dir)
            accept_event(session, events[0])
            session.commit()
            assert run_updates(session, "replay-a", 0)["snapshot"]["produced"] == 0

            for seq, event in enumerate(events[1:], start=2):
                ack = accept_event(session, event)
                assert ack == {"accepted": True, "duplicate": False, "seq": seq}
                session.commit()
            assert accept_event(session, events[1]) == {"accepted": True, "duplicate": True, "seq": 2}
            with pytest.raises(ReplayConflict, match="использован с другим содержимым"):
                accept_event(session, events[1].model_copy(update={"produced": 3}))

            view = run_updates(session, "replay-a", len(events) - 2)
            assert [event["type"] for event in view["events"]] == ["cycle_completed", "shift_finished"]
            assert view["next_after"] == len(events)
            assert view["snapshot"]["cycles"] == 2 and view["snapshot"]["produced"] == 4
            assert view["snapshot"]["downtime_seconds"] == 600 and view["snapshot"]["finished"]

            new_first_event = build_events(load_s01(s01_dir), "replay-b")[0]
            assert accept_event(session, new_first_event)["seq"] == 1
            assert run_updates(session, "replay-b", 0)["snapshot"]["produced"] == 0
    finally:
        engine.dispose()


@pytest.mark.parametrize(("time", "state"), [("08:11", "STOP"), ("08:35", "BREAK")])
def test_import_rejects_cycle_that_replay_cannot_count(s01_dir: Path, time: str, state: str) -> None:
    cycles = s01_dir / "cycles.csv"
    cycles.write_text(cycles.read_text(encoding="utf-8-sig").replace(stamp("08:10"), stamp(time)), encoding="utf-8")
    with pytest.raises(DataImportError, match=rf"cycles\.csv.*cycle_no=1.*{state}"):
        load_s01(s01_dir)


def test_rejected_events_leave_run_open_and_counters_unchanged(s01_dir: Path) -> None:
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    try:
        events = build_events(load_s01(s01_dir), "run-a")
        first, cycle, *_, finish = events
        with Session(engine) as session:
            import_s01(session, s01_dir)
            accept_event(session, first)
            accept_event(session, cycle)
            session.commit()
            exceeded = cycle.model_copy(update={"event_id": "overflow", "produced": 2**31 - 1})
            late = cycle.model_copy(update={
                "event_id": "late", "occurred_at": finish.occurred_at + timedelta(seconds=1),
            })
            for invalid in (finish, late, exceeded):
                with pytest.raises(ReplayConflict):
                    accept_event(session, invalid)
                session.commit()
            view = run_updates(session, "run-a", 2)
            assert view["next_after"] == 2 and view["events"] == []
            assert (view["snapshot"]["finished"], view["snapshot"]["produced"]) == (False, 2)
            for event in events[2:]:
                accept_event(session, event)
            session.commit()
            assert run_updates(session, "run-a", 2)["snapshot"]["finished"]
    finally:
        engine.dispose()


def test_finishing_during_a_stop_closes_its_duration(s01_dir: Path) -> None:
    states = s01_dir / "states.csv"
    contents = states.read_text(encoding="utf-8-sig")
    states.write_text(contents.replace(f"{stamp('09:00')},RUN", f"{stamp('09:00')},STOP"), encoding="utf-8")
    cycles = s01_dir / "cycles.csv"
    contents = cycles.read_text(encoding="utf-8-sig")
    cycles.write_text(contents.replace(stamp("09:00"), stamp("08:30")), encoding="utf-8")
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            import_s01(session, s01_dir)
            for event in build_events(load_s01(s01_dir), "ending-in-stop"):
                accept_event(session, event)
            session.commit()
            result = run_updates(session, "ending-in-stop", 0)["snapshot"]
            assert result["finished"] and result["downtime_seconds"] == 1800
    finally:
        engine.dispose()
