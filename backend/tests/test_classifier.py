import json
from io import BytesIO

import pytest

from oee.classifier import classify_stop
from oee.classifier import ollama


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
    [(PRESSURE, LEAK, "breakdown"), (HOPPER, PELLETS, "material")],
)
def test_local_model_recognizes_s01_and_cites_both_sources(monkeypatch, machine, master, category):
    monkeypatch.delenv("OEE_CLASSIFIER", raising=False)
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
        "category": "breakdown", "explanation": "Потеря давления связана с течью.", "needs_clarification": False,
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
