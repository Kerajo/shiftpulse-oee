from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from oee.data.csv_import import DataImportError, load_s01, load_shift, read_rows
from oee.api.notifications import notifications
from oee.data.models import Base, ReplayDiagnostic, ReplayRun
from oee.data.report import get_shift_report
from oee.data.repository import get_stop_detail, import_s01, save_decision, save_suggestion, store_shift
from oee.domain.shift import ShiftHeader, Suggestion, stop_detail, summarize
from oee.replay import diagnostics
from oee.replay.repository import ReplayConflict, accept_event, latest_run, run_updates
from oee.replay.schedule import INITIAL_DISPLAY_SECONDS, build_events
from oee.replay.worker import ReplayWorker, set_replay_speed, start_web_replay

DAY = "2026-11-01"


def test_stop_notifications_follow_current_review_and_latest_run(s01_dir):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        import_s01(session, s01_dir)
        run_id = start_web_replay(session, 60)["run_id"]
        run = session.get(ReplayRun, run_id)
        job = session.get(ReplayDiagnostic, (run_id, "D0"))
        proposal = dict(category="other", status="ok", needs_clarification=False, explanation="Проверка ОТК.")
        job.completed_at = job.ready_at
        job.suggestion = proposal
        assert notifications(session) == []
        run.playback_at = job.ready_at
        assert [n.kind for n in notifications(session)] == ["confirm"]
        for status, expected in [("ok", "clarify"), ("error", "unavailable")]:
            save_suggestion(session, "TPA-01", "S01", "D0",
                            dict(proposal, status=status, category=None, needs_clarification=status == "ok"))
            assert [n.kind for n in notifications(session)] == [expected]
        save_decision(session, "TPA-01", "S01", "D0", "other")
        run.finished = True
        assert [(n.kind, n.run_id) for n in notifications(session)] == [("finished", run_id)]
        run.created_at -= timedelta(minutes=1)
        start_web_replay(session, 60)
        assert notifications(session) == []
    engine.dispose()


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


def test_shift_report_weights_the_period_and_separates_unconfirmed_stops(s01_dir: Path) -> None:
    # Same shift code and stop ID on two different machines.
    for path in s01_dir.glob("*.csv"):
        source = path.read_text(encoding="utf-8")
        extra = source.split("\n", 1)[1].replace("TPA-01", "TPA-02").replace(DAY, "2026-11-02")
        if path.name == "shifts.csv":
            extra = extra.replace("3000,30,2,5", "3000,24,4,3")
        elif path.name == "states.csv":
            extra = extra.replace("08:30:00+05:00,RUN", "08:30:00+05:00,NO_SIGNAL")
        elif path.name == "quality.csv":
            extra = extra.replace("whole_shift,4,1", "observed_cycles_only,4,0")
        path.write_text(source + extra, encoding="utf-8")

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        for header in read_rows(s01_dir / "shifts.csv", ShiftHeader):
            store_shift(session, load_shift(s01_dir, header))
        save_suggestion(session, "TPA-02", "S01", "D0", {
            "category": "other", "explanation": "Проверить", "needs_clarification": False, "status": "ok",
        })
        save_decision(session, "TPA-01", "S01", "D0", "breakdown")
        session.commit()

        report = get_shift_report(session, None, None, None)
        assert [row.machine_id for row in report.shifts] == ["TPA-02", "TPA-01"]
        assert report.totals.shift_count == 2
        assert report.totals.stop_count == 2
        assert report.totals.good == 7 and report.totals.target_good == 8
        assert report.totals.oee == pytest.approx((3 * 15 + 4 * 6) / (3000 + 2400))
        assert report.totals.plan_ratio == 7 / 8
        assert report.totals.reject_ratio == 1 / 8
        assert report.totals.observed_planned_seconds == 5400
        assert report.totals.missing_seconds == 600
        assert report.totals.coverage == pytest.approx(1 - 600 / 7200)
        assert report.totals.quality_loss_seconds == 15
        assert report.totals.performance_loss_seconds == 4200 - (60 + 24)
        assert sum(reason.duration_seconds for reason in report.reasons) == report.totals.downtime_seconds == 1200
        assigned = {r.category: [s.machine_id for s in r.stops] for r in report.reasons if r.stops}
        assert assigned == {"breakdown": ["TPA-01"], "unclassified": ["TPA-02"]}

        day = date(2026, 11, 2)
        report = get_shift_report(session, day, day, "TPA-02")
        assert report.available.machine_ids == ["TPA-01", "TPA-02"]
        assert report.available.date_from == date(2026, 11, 1) and report.available.date_to == day
        assert report.totals.shift_count == 1 and report.machines[0].products == ["Корпус"]
        assert report.totals.oee == report.shifts[0].oee == 24 / 2400
        empty = get_shift_report(session, day, day, "TPA-01")
        assert empty.shifts == empty.machines == []
        assert empty.totals.shift_count == 0
        assert empty.totals.oee is empty.totals.plan_ratio is empty.totals.reject_ratio is None
    engine.dispose()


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


def test_switch_replay_speed_preserves_clock_and_event_sequence(s01_dir):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    origin = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with Session(engine) as session, session.begin():
        import_s01(session, s01_dir)
        run_id = start_web_replay(session, 60)["run_id"]
        session.get(ReplayRun, run_id).created_at = origin - timedelta(seconds=INITIAL_DISPLAY_SECONDS)

    for elapsed, multiplier, simulated_minutes in [(4, 2, 4), (6, 2, 8), (8, 1, 12), (10, 1, 14)]:
        now = origin + timedelta(seconds=elapsed)
        with Session(engine) as session, session.begin():
            set_replay_speed(session.get(ReplayRun, run_id), multiplier, now)
        ReplayWorker(engine).advance(now)
        with Session(engine) as session:
            state = run_updates(session, run_id, 0)
            start = datetime.fromisoformat(state["events"][0]["occurred_at"])
            assert datetime.fromisoformat(state["snapshot"]["as_of"]) == start + timedelta(minutes=simulated_minutes)

    ReplayWorker(engine).advance(origin + timedelta(hours=1))
    with Session(engine) as session:
        final = run_updates(session, run_id, 0)
        assert [event["seq"] for event in final["events"]] == list(range(1, 9))
        assert final["snapshot"]["finished"] and final["snapshot"]["produced"] == 4
        assert final["snapshot"]["downtime_seconds"] == 600
    engine.dispose()


def test_any_shift_can_start_first_and_replays_only_its_records(s01_dir):
    for path in s01_dir.glob("*.csv"):
        source = path.read_text(encoding="utf-8-sig")
        extra = source.split("\n", 1)[1].replace("TPA-01,S01,", "TPA-02,S10,")
        if path.name == "states.csv":
            extra = extra.replace(f"R1,{stamp('08:20')},{stamp('08:30')},RUN", f"R1,{stamp('08:20')},{stamp('08:30')},NO_SIGNAL")
        if path.name == "quality.csv":
            extra = extra.replace("whole_shift", "observed_cycles_only")
        path.write_text(source + extra, encoding="utf-8-sig")
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    worker = ReplayWorker(engine)
    with Session(engine) as session, session.begin():
        import_s01(session, s01_dir)
        header = read_rows(s01_dir / "shifts.csv", ShiftHeader)[1]
        summary = store_shift(session, load_shift(s01_dir, header))
        assert summary["missing_seconds"] == 600
        assert summary["coverage"] == pytest.approx(5 / 6)
        advanced_id = start_web_replay(session, 60, "TPA-02", "S10")["run_id"]
        session.get(ReplayRun, advanced_id).created_at -= timedelta(minutes=2)
        first_id = start_web_replay(session, 60)["run_id"]
        session.get(ReplayRun, first_id).created_at -= timedelta(minutes=1)
        assert start_web_replay(session, 60, "TPA-02", "S10")["run_id"] == advanced_id
    worker.advance(datetime.now(timezone.utc) + timedelta(days=1))
    with Session(engine) as session, session.begin():
        assert run_updates(session, advanced_id, 0)["snapshot"]["finished"]
        run_id = start_web_replay(session, 60, "TPA-02", "S10")["run_id"]
        assert start_web_replay(session, 60, "TPA-02", "S10")["run_id"] == run_id
        assert latest_run(session)["run_id"] == run_id
        previous = latest_run(session, ("TPA-01", "S01"))
        assert previous["run_id"] == first_id and previous["finished"]
        assert run_updates(session, previous["run_id"], 0)["events"][-1]["type"] == "shift_finished"
        assert latest_run(session, ("TPA-01", "S10")) is None
    worker.advance(datetime.now(timezone.utc) + timedelta(days=1))
    with Session(engine) as session:
        result = run_updates(session, run_id, 0)
        assert result["snapshot"]["finished"]
        assert result["snapshot"]["produced"] == summary["produced"]
        assert all(event["shift_id"] == "S10" for event in result["events"])
        assert any(event.get("state") == "NO_SIGNAL" for event in result["events"])
        session.get(ReplayRun, run_id).created_at -= timedelta(seconds=1)
        restarted = start_web_replay(session, 60, "TPA-02", "S10")
        assert restarted["run_id"] != run_id
        assert latest_run(session, ("TPA-02", "S10"))["run_id"] == restarted["run_id"]
    engine.dispose()


@pytest.mark.parametrize("outcome", ["breakdown", "conflict", "error"])
def test_live_diagnostics_wait_for_sources_and_keep_machine_counters(s01_dir, monkeypatch, outcome):
    messages = s01_dir / "messages.csv"
    messages.write_text(messages.read_text(encoding="utf-8-sig").replace(
        stamp("08:10"), f"{DAY}T08:10:07+05:00"
    ), encoding="utf-8")
    notes = s01_dir / "notes.csv"
    comment = ("Ждали сырьё. Гранулу подвезли к концу остановки." if outcome == "conflict"
               else "Устранили течь, после проверки запустились.")
    notes.write_text(notes.read_text(encoding="utf-8-sig").replace(stamp("08:11"), stamp("08:20"))
                     .replace("Течь, требуется ремонт.", comment), encoding="utf-8")
    monkeypatch.setenv("OEE_CLASSIFIER", "local")
    classify_locally = diagnostics.classify_stop
    requests = []

    def classify(evidence):
        requests.append(evidence)
        if outcome == "error":
            return Suggestion(status="error", category=None, needs_clarification=False,
                              explanation="Модель временно недоступна.")
        return classify_locally(evidence)

    monkeypatch.setattr(diagnostics, "classify_stop", classify)
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session, session.begin():
            import_s01(session, s01_dir)
            save_decision(session, "TPA-01", "S01", "D0", "other")
            run_id = start_web_replay(session, 1)["run_id"]
            started = session.get(ReplayRun, run_id).created_at.replace(tzinfo=timezone.utc)

        def advance_to(elapsed):
            now = started + timedelta(seconds=INITIAL_DISPLAY_SECONDS + elapsed)
            ReplayWorker(engine).advance(now=now)
            with Session(engine) as session:
                return run_updates(session, run_id, 0)

        at_stop = advance_to(10 * 60 + 3)
        assert at_stop["snapshot"]["state"] == "STOP"
        assert (at_stop["snapshot"]["cycles"], at_stop["snapshot"]["produced"]) == (1, 2)
        assert at_stop["snapshot"]["downtime_seconds"] == pytest.approx(3, abs=0.1)
        assert at_stop["diagnostics"] == []
        before_note = advance_to(19 * 60 + 59)
        machine, = before_note["diagnostics"]
        assert (machine["stop_id"], machine["type"]) == ("D0", "machine_message")
        assert machine["text"] == "Зафиксировано падение давления в контуре"
        assert datetime.fromisoformat(machine["occurred_at"]).second == 7
        assert before_note["snapshot"]["downtime_seconds"] == pytest.approx(599, abs=0.1)
        diagnostics.DiagnosticWorker(engine).advance()
        assert requests == []

        after_note = advance_to(20 * 60)
        note, = [row for row in after_note["diagnostics"] if row["type"] == "master_note"]
        assert note["text"] == comment
        assert datetime.fromisoformat(note["occurred_at"]) == datetime.fromisoformat(stamp("08:20"))
        finished = advance_to(60 * 60 + 1)
        assert finished["snapshot"]["finished"]
        assert finished["snapshot"]["downtime_seconds"] == 600
        assert finished["snapshot"]["produced"] == 4
        assert finished["diagnostics_pending"] and finished["next_after"] == 8

        diagnostics.DiagnosticWorker(engine).advance()
        diagnostics.DiagnosticWorker(engine).advance()  # A new worker must not issue a second request.
        assert len(requests) == 1
        assert [row["message"] for row in requests[0]["messages"]] == [machine["text"]]
        assert [row["comment"] for row in requests[0]["notes"]] == [comment]
        with Session(engine) as session:
            update = run_updates(session, run_id, finished["next_after"])
            assert update["events"] == [] and not update["diagnostics_pending"]
            history = update["diagnostics"]
            assert [row["type"] for row in history] == [
                "machine_message", "master_note", "analysis_started", "analysis_result",
            ]
            assert len({row["id"] for row in history}) == len(history)
            result = history[-1]["suggestion"]
            assert result["status"] == ("error" if outcome == "error" else "ok")
            assert result["needs_clarification"] == (outcome == "conflict")
            assert result["category"] == ("breakdown" if outcome == "breakdown" else None)
            assert datetime.fromisoformat(history[-1]["occurred_at"]) >= datetime.fromisoformat(note["occurred_at"])
            assert run_updates(session, run_id, 8)["diagnostics"] == history
            assert get_stop_detail(session, "TPA-01", "S01", "D0")["decision"] == "other"
    finally:
        engine.dispose()


@pytest.mark.parametrize("matching", [True, False])
def test_restore_archived_diagnostic_after_clear(s01_dir, matching):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session, session.begin():
        import_s01(session, s01_dir)
        run_id = start_web_replay(session, 60)["run_id"]
        run = session.get(ReplayRun, run_id)
        job = session.get(ReplayDiagnostic, (run_id, "D0"))
        run.finished = True
        run.playback_at = job.completed_at = job.claimed_at = job.ready_at
        if not matching:
            job.evidence = {**job.evidence, "notes": []}
        save_suggestion(session, "TPA-01", "S01", "D0", {
            "category": "breakdown", "status": "ok", "needs_clarification": False, "explanation": "Течь.",
        })
        before = run_updates(session, run_id, 0)
        assert before["diagnostics_cleared"]
        diagnostics.restore_cleared_diagnostics(session, run)
        after = run_updates(session, run_id, 0)
        assert not after["diagnostics_cleared"] and after["diagnostics_pending"] == (not matching)
        assert before["snapshot"] == after["snapshot"] and before["events"] == after["events"]
        if matching:
            assert after["diagnostics"][-1]["suggestion"]["category"] == "breakdown"
        else:
            assert job.claimed_at is None and job.completed_at is None and job.suggestion is None
        diagnostics.restore_cleared_diagnostics(session, run)
        assert run_updates(session, run_id, 0) == after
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
            assert not view["diagnostics"] and not view["diagnostics_pending"]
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
