"""Check the exposed S01 demo routes without credentials or changeable data."""

import argparse
import http.client
from urllib.parse import urlsplit


def local_endpoint(url: str) -> tuple[str, int, bool]:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Invalid HTTP origin") from exc
    if (
        parts.scheme not in ("http", "https")
        or parts.hostname not in ("127.0.0.1", "::1")
        or parts.username is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or port == 0
    ):
        raise argparse.ArgumentTypeError("Use an HTTP(S) origin on 127.0.0.1 or [::1]")
    secure = parts.scheme == "https"
    return parts.hostname, port or (443 if secure else 80), secure


def check_demo_http(endpoint: tuple[str, int, bool]) -> list[str]:
    host, port, secure = endpoint
    connection_type = http.client.HTTPSConnection if secure else http.client.HTTPConnection
    errors: list[str] = []

    def check(
        method: str,
        path: str,
        statuses: set[int],
        headers: dict[str, str] | None = None,
    ) -> None:
        connection = connection_type(host, port, timeout=5)
        origin = (headers or {}).get("Origin")
        try:
            # Empty POST bodies provide no event payload. No redirects or proxies are used.
            connection.request(method, path, headers=headers or {})
            with connection.getresponse() as response:
                if response.status not in statuses:
                    expected = ", ".join(map(str, sorted(statuses)))
                    errors.append(f"{method} {path}: HTTP {response.status}, expected {expected}")
                for header in response.headers.get_all("Access-Control-Allow-Origin", ()):
                    if origin and any(value.strip() in {"*", origin} for value in header.split(",")):
                        errors.append(f"{method} {path}: grants access to the untrusted origin")
        finally:
            connection.close()

    check("GET", "/", {200})
    check("GET", "/api/readyz", {200})
    foreign_origin = "https://untrusted.invalid"
    check("GET", "/api/readyz", {200, 403}, {"Origin": foreign_origin})
    check(
        "OPTIONS",
        "/api/readyz",
        {200, 204, 400, 403, 404, 405},
        {
            "Origin": foreign_origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    check("POST", "/api/events", {404})
    check("POST", "/events", {404})
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080", type=local_endpoint)
    args = parser.parse_args()
    try:
        errors = check_demo_http(args.base_url)
    except (OSError, http.client.HTTPException) as exc:
        print(f"Demo HTTP checks failed: {exc}")
        return 1
    if errors:
        for error in errors:
            print(error)
        return 1
    print("Demo HTTP checks passed: same-origin web/API, foreign origin denied, both event paths closed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
