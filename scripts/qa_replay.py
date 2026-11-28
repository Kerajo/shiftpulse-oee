"""Run inside a disposable API container against its real PostgreSQL database.

This test creates its own S01 run. Run the full demo replay afterwards.
"""

import http.client
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4


def request(method, path, status=200, *, body=None, token=None):
    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=15)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        payload = json.load(response)
        assert response.status == status, f"{method} {path}: expected {status}, got {response.status}"
        return payload
    finally:
        connection.close()


def check_replay():
    token = Path(os.environ["REPLAY_TOKEN_FILE"]).read_text(encoding="ascii").strip()
    shift = request("GET", "/api/shifts/TPA-01/S01")
    first = shift["intervals"][0]
    run_id = "qa-" + uuid4().hex
    base = {"machine_id": "TPA-01", "shift_id": "S01", "run_id": run_id}
    start = {
        **base, "type": "state_changed", "event_id": "state:" + first["record_id"],
        "occurred_at": first["start"], "state": first["state"], "record_id": first["record_id"],
    }
    first_cycle = {
        **base, "type": "cycle_completed", "event_id": "cycle:1", "cycle_no": 1,
        "occurred_at": (datetime.fromisoformat(first["start"]) + timedelta(seconds=30)).isoformat(),
        "produced": 2,
    }
    run_path = "/api/runs/" + run_id

    def send(event, expected=200):
        return request("POST", "/events", expected, body=event, token=token)

    request("POST", "/events", 401, body=start)
    request("POST", "/events", 401, body=start, token="non-matching-test-credential")
    send({**start, "shift_id": "missing-shift"}, 404)
    send({**start, "occurred_at": "2026-11-01T08:00:00"}, 422)
    send(first_cycle, 409)
    request("GET", run_path, 404)

    # Same first event races the creation of the run. The second burst races its counters.
    workers = 6
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for sequence, event in enumerate((start, first_cycle), start=1):
            acknowledgements = list(pool.map(send, [event] * workers))
            assert all(a["accepted"] and a["seq"] == sequence for a in acknowledgements)
            assert sum(a["duplicate"] is False for a in acknowledgements) == 1
            current = request("GET", run_path)
            assert current["snapshot"]["cycles"] == sequence - 1
            assert current["snapshot"]["produced"] == 2 * (sequence - 1)
            assert [entry["seq"] for entry in current["events"]] == list(range(1, sequence + 1))
            assert current["next_after"] == sequence

    send({**first_cycle, "produced": 3}, 409)
    send({**first_cycle, "event_id": "qa:late", "occurred_at": start["occurred_at"]}, 409)
    after_shift = datetime.fromisoformat(shift["end"]) + timedelta(seconds=1)
    send({**first_cycle, "event_id": "cycle:2", "cycle_no": 2, "occurred_at": after_shift.isoformat()}, 409)
    send({**first_cycle, "event_id": "qa:invalid", "produced": -1}, 422)
    send({**base, "type": "shift_finished", "event_id": "shift:finished", "occurred_at": shift["end"]}, 409)

    tail = request("GET", run_path + "?after=1")
    assert [event["event_id"] for event in tail["events"]] == [first_cycle["event_id"]]
    assert tail["next_after"] == 2 and tail["snapshot"]["produced"] == 2
    assert tail["snapshot"]["finished"] is False
    assert request("GET", run_path + "?after=2")["events"] == []
    print(f"Internal replay passed: two bursts of {workers} concurrent deliveries, "
          "two committed events, two parts; rejected events left the cursor unchanged.")


if __name__ == "__main__":
    check_replay()
