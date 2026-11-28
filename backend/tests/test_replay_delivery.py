import json

import httpx
import pytest

from oee.domain.events import CycleCompleted, StateChanged
from oee.replay import __main__ as cli


def test_retry_sends_identical_event_after_ambiguous_failure(monkeypatch) -> None:
    bodies = []

    def receive(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        if len(bodies) == 1:
            raise httpx.ReadTimeout("connection lost after commit")
        return httpx.Response(200, json={"accepted": True, "duplicate": True, "seq": 2})

    monkeypatch.setattr(cli.time, "sleep", lambda _: None)
    event = CycleCompleted(
        run_id="run-a",
        event_id="cycle:1",
        machine_id="TPA-01",
        shift_id="S01",
        cycle_no=1,
        produced=2,
        occurred_at="2026-11-01T08:00:30+05:00",
    )
    with httpx.Client(transport=httpx.MockTransport(receive)) as client:
        cli.send_event(client, "http://api:8000/events", event)
    assert bodies == [event.model_dump(mode="json")] * 2


def test_success_status_requires_a_valid_event_ack() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, text="Unexpected HTML"))
    )
    event = CycleCompleted(
        run_id="run-a",
        event_id="cycle:1",
        machine_id="TPA-01",
        shift_id="S01",
        cycle_no=1,
        produced=2,
        occurred_at="2026-11-01T08:00:30+05:00",
    )
    with client, pytest.raises(cli.ReplayDeliveryError, match="API не подтвердил"):
        cli.send_event(client, "http://api:8000/events", event)


def test_play_publishes_zero_counters_before_accelerated_schedule(monkeypatch) -> None:
    first = StateChanged(
        run_id="run-a",
        event_id="state:S01-R0",
        machine_id="TPA-01",
        shift_id="S01",
        record_id="S01-R0",
        state="RUN",
        occurred_at="2026-11-01T08:00:00+05:00",
    )
    cycle = CycleCompleted(
        run_id="run-a",
        event_id="cycle:1",
        machine_id="TPA-01",
        shift_id="S01",
        cycle_no=1,
        produced=2,
        occurred_at="2026-11-01T08:00:30+05:00",
    )
    actions = []
    monkeypatch.setattr(cli.time, "sleep", lambda seconds: actions.append(seconds))
    monkeypatch.setattr(cli.time, "monotonic", lambda: 10.0)
    monkeypatch.setattr(cli, "send_event", lambda client, url, event: actions.append(event.event_id))
    cli.play(None, "http://api:8000/events", [first, cycle], 240)
    assert actions == ["state:S01-R0", 1.0, 0.125, "cycle:1"]
