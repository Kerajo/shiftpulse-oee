import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier, Event
from unittest.mock import Mock

import httpx
import pytest

from oee.classifier import classify_stop
from oee.classifier import ollama, openai


PRESSURE = "Зафиксировано падение давления в контуре"
LEAK = "Устранили течь, после проверки запустились."
HOPPER = "Нижний уровень в бункере"
PELLETS = "Гранулу подвезли только к концу остановки."


def stop(machine: str, master: str) -> dict:
    return {
        "messages": [{"record_id": "A0", "message": machine}],
        "notes": [{"record_id": "N0", "comment": master}],
    }


@pytest.mark.parametrize(
    ("machine", "master", "category"),
    [(PRESSURE, LEAK, "breakdown"), (HOPPER, PELLETS, "material"),
     ("Цикл остановлен с панели", "Пересчитывали тару по просьбе ОТК.", "other")],
)
def test_local_model_recognizes_s01_and_cites_both_sources(monkeypatch, machine, master, category):
    monkeypatch.setenv("OEE_CLASSIFIER", "local")
    result = classify_stop(stop(machine, master))

    assert result.category == category
    assert result.status == "ok"
    assert not result.needs_clarification
    assert machine in result.explanation
    assert master.rstrip(".") in result.explanation


@pytest.mark.parametrize("master", ["Шла плановая смена формы, аварии не было", "Уведомление обработано", ""])
def test_local_model_abstains_on_conflict_or_lack_of_evidence(monkeypatch, master):
    monkeypatch.setenv("OEE_CLASSIFIER", "local")
    result = classify_stop(stop(PRESSURE, master))

    assert result.category is None
    assert result.needs_clarification
    assert result.status == "ok"


def test_configured_ollama_uses_schema_and_grounding(monkeypatch):
    monkeypatch.setenv("OEE_CLASSIFIER", "ollama")
    monkeypatch.setenv("OEE_OLLAMA_URL", "http://127.0.0.1:11434")
    content = {
        "machine_signal": "breakdown", "master_observation": "breakdown", "explanation": "Потеря давления связана с течью.",
        "quotes": [{"record_id": "A0", "text": "падение давления"}, {"record_id": "N0", "text": "Устранили течь"}],
    }

    def fake_response(request, timeout):
        payload = json.loads(request.data)
        assert request.full_url == "http://127.0.0.1:11434/api/chat"
        assert payload["format"]["type"] == "object"
        assert payload["stream"] is False
        assert timeout > 0
        return BytesIO(json.dumps({"message": {"content": json.dumps(content)}, "done": True}).encode())

    monkeypatch.setattr(ollama, "urlopen", fake_response)
    assert classify_stop(stop(PRESSURE, LEAK)).category == "breakdown"
    content["quotes"][0]["text"] = "выдуманная причина"
    result = classify_stop(stop(PRESSURE, LEAK))
    assert result.category is None
    assert result.status == "error"


def test_ollama_timeout_preserves_manual_path(monkeypatch):
    monkeypatch.setenv("OEE_CLASSIFIER", "ollama")

    def timeout(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(ollama, "urlopen", timeout)
    result = classify_stop(stop(PRESSURE, LEAK))
    assert result.category is None
    assert result.status == "error"
    assert "вручную" in result.explanation


def grounded_answer():
    return {
        "machine_signal": "breakdown", "master_observation": "breakdown", "explanation": "Падение давления объясняется течью.",
        "quotes": [{"record_id": "A0", "text": "падение давления"}, {"record_id": "N0", "text": "Устранили течь"}],
    }


def envelope(answer):
    return {
        "status": "completed", "model": "unit-test-snapshot",
        "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "role": "assistant", "status": "completed",
             "content": [{"type": "output_text", "text": json.dumps(answer)}]},
        ],
    }


def http_response(body, status=200):
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    return httpx.Response(status, json=body, request=request)


@pytest.fixture
def openai_http(monkeypatch):
    for variable in ("OEE_CLASSIFIER", "OPENAI_API_KEY_FILE", "OPENAI_MODEL"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-environment-credential")
    post = Mock(return_value=http_response(envelope(grounded_answer())))
    monkeypatch.setattr(openai.httpx, "post", post)
    return post


def test_default_openai_request_and_verified_sources(openai_http):
    detail = stop(PRESSURE, LEAK)
    detail["decision"] = "other"
    result = classify_stop(detail)

    openai_http.assert_called_once()
    args, kwargs = openai_http.call_args
    assert args == ("https://api.openai.com/v1/responses",)
    assert kwargs["headers"] == {"Authorization": "Bearer test-environment-credential"}
    assert kwargs["follow_redirects"] is False
    assert 0 < kwargs["timeout"] < 20
    payload = kwargs["json"]
    assert payload["model"] == "gpt-6-luna"
    assert payload["store"] is False
    assert json.loads(payload["input"]) == [
        {"record_id": "A0", "source": "machine", "text": PRESSURE},
        {"record_id": "N0", "source": "master", "text": LEAK},
    ]
    fmt = payload["text"]["format"]
    assert fmt["type"] == "json_schema" and fmt["strict"] is True
    for schema in (fmt["schema"], fmt["schema"]["$defs"]["Quote"]):
        assert schema["additionalProperties"] is False and set(schema["required"]) == set(schema["properties"])

    assert result.status == "ok" and result.category == "breakdown"
    assert result.provider == "openai" and result.model == "unit-test-snapshot"
    assert "падение давления" in result.explanation and "Устранили течь" in result.explanation


def test_openai_reads_secret_file_first_and_accepts_model_override(monkeypatch, tmp_path, openai_http):
    path = tmp_path / "api-key"
    path.write_bytes(b"\xef\xbb\xbftest-file-credential\r\n")
    monkeypatch.setenv("OPENAI_API_KEY_FILE", str(path))
    monkeypatch.setenv("OPENAI_MODEL", "configured-test-model")
    assert classify_stop(stop(PRESSURE, LEAK)).status == "ok"
    kwargs = openai_http.call_args.kwargs
    assert kwargs["headers"]["Authorization"] == "Bearer test-file-credential"
    assert kwargs["json"]["model"] == "configured-test-model"


@pytest.mark.parametrize("file_contents", [None, b"", b"\xff", b"invalid\r\ncredential"])
def test_configured_unusable_file_fails_without_using_environment(monkeypatch, tmp_path, openai_http, file_contents):
    path = tmp_path / "secret-file"
    if file_contents is not None:
        path.write_bytes(file_contents)
    monkeypatch.setenv("OPENAI_API_KEY_FILE", str(path))
    result = classify_stop(stop(PRESSURE, LEAK))
    assert result.status == "error" and result.category is None
    assert "вручную" in result.explanation and str(path) not in result.explanation
    openai_http.assert_not_called()


def test_openai_without_key_keeps_manual_selection(monkeypatch, openai_http):
    monkeypatch.delenv("OPENAI_API_KEY")
    result = classify_stop(stop(PRESSURE, LEAK))
    assert result.status == "error" and result.category is None
    assert "OpenAI" in result.explanation and "вручную" in result.explanation
    openai_http.assert_not_called()


def test_missing_evidence_does_not_make_an_openai_call(openai_http):
    result = classify_stop(stop(PRESSURE, " "))
    assert result.needs_clarification and result.category is None
    assert result.model is None and result.provider is None
    openai_http.assert_not_called()


def test_openai_abstains_on_conflicting_records(openai_http):
    answer = grounded_answer()
    answer.update(master_observation="material", explanation="Записи расходятся. Уточните причину у мастера.")
    answer["quotes"][1]["text"] = "Гранулу подвезли"
    openai_http.return_value = http_response(envelope(answer))
    result = classify_stop(stop(PRESSURE, PELLETS))
    assert result.status == "ok" and result.category is None and result.needs_clarification
    assert result.provider == "openai"


@pytest.mark.parametrize(("machine", "master", "signal", "observation", "expected"), [
    (HOPPER, PELLETS, "material", "material", "material"),
    ("Цикл остановлен с панели", "Пересчитывали тару по просьбе ОТК.", "stop_only", "other", "other"),
    ("Автоматический цикл прерван", "Подробностей в журнале нет.", "stop_only", "unclear", None),
])
def test_suggestion_from_independent_observations(openai_http, machine, master, signal, observation, expected):
    answer = {
        "machine_signal": signal, "master_observation": observation,
        "quotes": [{"record_id": "A0", "text": machine}, {"record_id": "N0", "text": master}],
        "explanation": f"{machine}. {master}",
    }
    openai_http.return_value = http_response(envelope(answer))
    result = classify_stop(stop(machine, master))
    assert result.status == "ok" and result.category == expected
    assert result.needs_clarification == (expected is None)


@pytest.mark.parametrize("failure", [
    "incomplete", "refusal", "no message", "malformed json", "invalid category", "invented quote",
    "single source", "invalid observation",
])
def test_openai_rejects_unusable_response(openai_http, failure):
    answer = grounded_answer()
    if failure == "invalid category":
        answer["machine_signal"] = "overheat"
    elif failure == "invented quote":
        answer["quotes"][0]["text"] = "придуманное обоснование"
    elif failure == "single source":
        answer["quotes"].pop()
    elif failure == "invalid observation":
        answer["master_observation"] = "stop_only"

    body = envelope(answer)
    if failure == "incomplete":
        body["status"] = "incomplete"
    elif failure == "refusal":
        body["output"][-1]["content"] = [{"type": "refusal", "refusal": "sensitive-provider-response"}]
    elif failure == "no message":
        body["output"] = []
    elif failure == "malformed json":
        body["output"][-1]["content"][0]["text"] = "sensitive-provider-response"
    openai_http.return_value = http_response(body)
    result = classify_stop(stop(PRESSURE, LEAK))
    assert result.status == "error" and result.category is None
    assert "вручную" in result.explanation and "sensitive-provider-response" not in result.explanation


@pytest.mark.parametrize("status", [302, 401, 403, 404, 429, 500])
def test_openai_http_failure_is_redacted_without_retry(openai_http, status):
    openai_http.return_value = http_response({"error": "test-environment-credential"}, status)
    result = classify_stop(stop(PRESSURE, LEAK))
    assert result.status == "error" and result.category is None
    assert "вручную" in result.explanation and "test-environment-credential" not in result.model_dump_json()
    openai_http.assert_called_once()


def test_openai_timeout_is_redacted_without_retry(openai_http):
    openai_http.side_effect = httpx.ReadTimeout("sensitive-provider-response")
    result = classify_stop(stop(PRESSURE, LEAK))
    assert result.status == "error" and result.category is None
    assert "вручную" in result.explanation and "sensitive-provider-response" not in result.explanation
    openai_http.assert_called_once()


def test_remote_requests_are_bounded_per_process(openai_http):
    reached_transport = Barrier(5)
    release = Event()

    def slow_response(*args, **kwargs):
        reached_transport.wait(timeout=5)
        assert release.wait(timeout=5)
        return http_response(envelope(grounded_answer()))

    openai_http.side_effect = slow_response
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = [pool.submit(classify_stop, stop(PRESSURE, LEAK)) for _ in range(4)]
        try:
            reached_transport.wait(timeout=5)
            busy = classify_stop(stop(PRESSURE, LEAK))
            assert busy.status == "error" and "занята" in busy.explanation
            assert openai_http.call_count == 4
        finally:
            release.set()
        assert all(future.result().status == "ok" for future in pending)
