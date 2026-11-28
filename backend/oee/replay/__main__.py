import argparse
import json
import math
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx

from oee.data.csv_import import DataImportError, load_s01
from oee.domain.events import ReplayEventBody
from oee.replay.schedule import INITIAL_DISPLAY_SECONDS, build_events, playback_offset
from oee.security import ReplayTokenConfigurationError, read_replay_token


class ReplayDeliveryError(RuntimeError):
    pass


def send_event(client: httpx.Client, api_url: str, event: ReplayEventBody) -> None:
    for attempt in range(3):
        try:
            response = client.post(api_url, json=event.model_dump(mode="json"))
        except httpx.RequestError:
            problem = "нет ответа от API"
        else:
            if response.is_success:
                try:
                    ack = response.json()
                except (UnicodeError, json.JSONDecodeError):
                    ack = None
                if isinstance(ack, dict) and ack.get("accepted") is True:
                    return
                raise ReplayDeliveryError(f"{event.event_id}: API не подтвердил приём")
            problem = f"HTTP {response.status_code}"
            if response.status_code not in {408, 429, 500, 502, 503, 504}:
                break
        if attempt < 2:
            time.sleep(0.25 * (2**attempt))
    raise ReplayDeliveryError(f"{event.event_id}: {problem}")


def play(client: httpx.Client, api_url: str, events: list[ReplayEventBody], speed: float) -> None:
    first, *remaining = events
    send_event(client, api_url, first)
    # Allow the polling UI to display RUN with zero counters.
    time.sleep(INITIAL_DISPLAY_SECONDS)
    started_at = time.monotonic()
    for event in remaining:
        deadline = started_at + playback_offset(event, first, speed)
        delay = deadline - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        send_event(client, api_url, event)


def main() -> int:
    parser = argparse.ArgumentParser(description="Воспроизвести смену станка TPA-01/S01.")
    parser.add_argument("--data-dir", type=Path, default=os.getenv("DATA_DIR", "/data/basic/S01"))
    parser.add_argument("--api-url", default=os.getenv("REPLAY_API_URL", "http://api:8000/events"))
    parser.add_argument("--speed", type=float, default=os.getenv("REPLAY_SPEED", "240"))
    parser.add_argument("--run-id", default=None, help="Идентификатор прогона для повторной доставки.")
    args = parser.parse_args()
    if not math.isfinite(args.speed) or args.speed <= 0:
        parser.error("--speed должен быть конечным положительным числом")
    if args.run_id is not None and not 0 < len(args.run_id) <= 100:
        parser.error("--run-id должен содержать от 1 до 100 символов")

    try:
        token = read_replay_token()
        data = load_s01(args.data_dir)
        run_id = args.run_id or str(uuid4())
        events = build_events(data, run_id)
        print(f"Прогон {run_id}. Событий: {len(events)}. Ускорение: ×{args.speed:g}.", flush=True)
        with httpx.Client(
            headers={"Authorization": f"Bearer {token}"},
            timeout=5.0,
            trust_env=False,
        ) as client:
            play(client, args.api_url, events, args.speed)
    except (DataImportError, ReplayTokenConfigurationError, ReplayDeliveryError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Прогон остановлен.", file=sys.stderr)
        return 130
    print(f"Прогон {run_id} завершён.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
