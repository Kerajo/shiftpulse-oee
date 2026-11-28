"""Check the HTTP contract used by the S01 dashboard and offline Swagger UI."""

import argparse
import http.client
import json
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from security.check_demo_http import local_endpoint
from verify_demo import SHIFT, verify_totals


STOP = "/api/shifts/{machine_id}/{shift_id}/stops/{record_id}"
SHIFT_PATH = "/api/shifts/{machine_id}/{shift_id}"
RUN = "/api/runs/{run_id}"


class SwaggerAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        asset = attributes.get("src") if tag == "script" else None
        if tag == "link" and attributes.get("rel") in {"stylesheet", "icon", "shortcut icon"}:
            asset = attributes.get("href")
        if asset and not asset.startswith("data:"):
            self.urls.append(asset)


def check_api(url):
    host, port, secure = local_endpoint(url)
    connection_type = http.client.HTTPSConnection if secure else http.client.HTTPConnection
    count = 0

    def request(method, path, status=200, body=None, *, raw=False):
        nonlocal count
        connection = connection_type(host, port, timeout=10)
        try:
            headers = {"Content-Type": "application/json"} if body is not None else {}
            connection.request(method, path, json.dumps(body) if body is not None else None, headers)
            response = connection.getresponse()
            payload = response.read()
            assert response.status == status, f"{method} {path}: expected {status}, got {response.status}"
            mime = response.headers.get_content_type()
            count += 1
            if raw:
                return mime, payload
            assert mime == "application/json", f"{path}: {mime}"
            return json.loads(payload)
        finally:
            connection.close()

    # Verify the public entry point serves the actual UI and all its declared assets.
    request("GET", "/livez", 404, raw=True)
    mime, page = request("GET", "/docs/", raw=True)
    assert mime == "text/html" and b"swagger" in page.lower(), "Missing Swagger UI"
    assets = SwaggerAssets()
    assets.feed(page.decode("utf-8"))
    types = set()
    for asset in assets.urls:
        target = urlsplit(urljoin(url.rstrip("/") + "/docs/", asset))
        assert (target.scheme, target.netloc) == (urlsplit(url).scheme, urlsplit(url).netloc), asset
        path = target.path + ("?" + target.query if target.query else "")
        mime, payload = request("GET", path, raw=True)
        assert payload, asset
        types.add(mime)
    assert "text/css" in types and types & {"text/javascript", "application/javascript"}, types

    spec = request("GET", "/api/openapi.json")
    assert spec["openapi"].startswith("3.") and spec["info"]["title"]
    cases = [
        ("get", SHIFT_PATH, [200, 404]),
        ("get", STOP, [200, 404]),
        ("post", STOP + "/suggestion", [200, 404, 409]),
        ("put", STOP + "/decision", [200, 404, 422]),
        ("post", "/api/import/s01", [200, 422]),
        ("get", "/api/runs/latest", [200]),
        ("get", RUN, [200, 404, 422]),
        ("post", "/events", [200, 401, 404, 409, 422]),
        ("get", "/livez", [200]),
        ("get", "/api/readyz", [200, 503]),
    ]
    for method, path, statuses in cases:
        operation = spec["paths"][path][method]
        responses = operation["responses"]
        assert set(map(str, statuses)) <= responses.keys(), f"{method} {path}: {responses.keys()}"
        for status in statuses:
            schema = responses[str(status)]["content"]["application/json"]["schema"]
            variants = schema.get("anyOf", [schema])
            assert any("$ref" in item or item.get("properties") for item in variants), (
                f"{method} {path}: undocumented {status} response"
            )
        if path == "/events":
            schemes = spec["components"]["securitySchemes"]
            assert any(
                schemes[name].get("scheme") == "bearer"
                for requirement in operation["security"] for name in requirement
            )
        else:
            assert not operation.get("security", spec.get("security")), f"{path}: unexpected credentials"

    # Verify that every local JSON reference names a component in this document.
    pending = [spec]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"]
                assert ref.startswith("#/"), ref
                target = spec
                for key in ref[2:].split("/"):
                    target = target[key.replace("~1", "/").replace("~0", "~")]
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)

    summary = request("GET", SHIFT)
    verify_totals(summary)
    latest = request("GET", "/api/runs/latest")
    if latest is not None:
        snapshot = request("GET", "/api/runs/" + latest["run_id"])["snapshot"]
        assert snapshot["run_id"] == latest["run_id"]
        assert snapshot["cycles"] >= latest["cycles"] and snapshot["produced"] >= latest["produced"]
    stop = SHIFT + "/stops/" + summary["stops"][0]["record_id"]
    initial = request("GET", stop)
    missing_stop = SHIFT + "/stops/no-such-stop"
    for path in ["/api/shifts/unknown/S01", SHIFT + "-missing", missing_stop, "/api/runs/no-such-run"]:
        assert request("GET", path, 404)["detail"]
    assert request("POST", missing_stop + "/suggestion", 404)["detail"]
    assert request("PUT", missing_stop + "/decision", 404, {"category": "other"})["detail"]
    for invalid in [{}, {"category": None}, {"category": "unsupported"}]:
        assert request("PUT", stop + "/decision", 422, invalid)["detail"]
    for cursor in ["-1", "invalid"]:
        assert request("GET", "/api/runs/no-such-run?after=" + cursor, 422)["detail"]
    assert request("POST", SHIFT, 405)["detail"]
    assert request("GET", stop)["decision"] == initial["decision"]
    verify_totals(request("GET", SHIFT))
    print(f"Public API and Swagger passed: {count} HTTP responses, {len(cases)} OpenAPI operations.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    check_api(parser.parse_args().url)
