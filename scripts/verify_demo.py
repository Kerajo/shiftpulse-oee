import argparse
import ipaddress
import json
import math
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener


SHIFT = "/api/shifts/TPA-01/S01"
EXPECTED_TOTALS = {
    "target_good": 1500,
    "produced": 1440,
    "rejected": 72,
    "good": 1368,
    "shortfall": 132,
    "planned_seconds": 27000,
    "run_seconds": 24000,
    "downtime_seconds": 3000,
    "availability": 400 / 450,
    "performance": 0.9,
    "quality": 0.95,
    "oee": 0.76,
}


def verify_totals(summary: dict) -> None:
    for key, expected in EXPECTED_TOTALS.items():
        if not math.isclose(summary[key], expected):
            raise AssertionError(f"{key}: {summary[key]} != {expected}")
    assert len(summary["intervals"]) == 7
    assert [stop["duration_seconds"] for stop in summary["stops"]] == [1800, 1200]


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверка локального прототипа OEE на S01.")
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--decisions", action="store_true", help="Проверить классификацию и изменить причины в демо.")
    parser.add_argument("--persisted", action="store_true", help="Проверить сохранение изменения после перезапуска.")
    parser.add_argument("--replay", action="store_true", help="Проверить завершённый прогон эмулятора.")
    args = parser.parse_args()
    origin = urlsplit(args.url)
    if (
        origin.scheme != "http"
        or not origin.hostname
        or not ipaddress.ip_address(origin.hostname).is_loopback
        or origin.username
        or origin.path not in ("", "/")
        or origin.query
        or origin.fragment
    ):
        parser.error("--url должен быть локальным адресом HTTP, например http://127.0.0.1:8080")
    opener = build_opener(ProxyHandler({}))

    def call(path: str, *, method: str = "GET", data: dict | None = None):
        request = Request(
            args.url.rstrip("/") + path,
            data=json.dumps(data).encode("utf-8") if data is not None else None,
            headers={"Content-Type": "application/json"} if data is not None else {},
            method=method,
        )
        with opener.open(request, timeout=20) as response:
            return json.load(response)

    assert call("/api/readyz")["status"] == "ready"
    summary = call(SHIFT)
    verify_totals(summary)
    first, second = (f"{SHIFT}/stops/{stop['record_id']}" for stop in summary["stops"])

    if args.decisions:
        for path, category in ((first, "breakdown"), (second, "material")):
            detail = call(path)
            assert detail["messages"] and detail["notes"]
            suggestion = call(path + "/suggestion", method="POST")
            assert suggestion["category"] == category, suggestion
            assert suggestion["explanation"] and not suggestion["needs_clarification"]
            call(path + "/decision", method="PUT", data={"category": category})
        before = call(SHIFT)
        assert before["minutes_by_category"]["breakdown"] == 30
        assert before["minutes_by_category"]["material"] == 20
        call(first + "/decision", method="PUT", data={"category": "other"})
        print("Подтверждена классификация обеих остановок и перенос 30 минут.")

    if args.decisions or args.persisted:
        updated = call(SHIFT)
        verify_totals(updated)
        assert updated["minutes_by_category"]["other"] == 30
        assert updated["minutes_by_category"]["material"] == 20
        assert updated["minutes_by_category"]["breakdown"] == 0
        assert call(first)["decision"] == "other"
        verify_totals(call("/api/import/s01", method="POST"))
        assert call(first)["decision"] == "other"
        print("Решение мастера сохранено, повторный импорт даёт те же показатели.")

    if args.replay:
        run = call("/api/runs/latest")
        assert run and run["finished"], "Эмулятор ещё не завершён."
        assert (run["cycles"], run["produced"], run["downtime_seconds"]) == (720, 1440, 3000)
        updates = call(f"/api/runs/{run['run_id']}?after=0")
        events = updates["events"]
        assert len(events) == 728 and updates["next_after"] == 728
        assert [event["seq"] for event in events] == list(range(1, 729))
        assert events[-2]["type"] == "cycle_completed" and events[-2]["cycle_no"] == 720
        assert events[-1]["type"] == "shift_finished"
        print("Эмулятор: 728 событий, 720 циклов, 1 440 деталей и 50 минут простоя.")

    print("S01: 1 368 годных, 72 бракованных детали, OEE 76%.")


if __name__ == "__main__":
    main()
