import os
from threading import BoundedSemaphore

import httpx

from oee.domain.shift import Category, Suggestion

from .local import MODEL
from .ollama import classify_with_ollama
from .openai import OpenAIKeyError, classify_with_openai
from .types import CATEGORY_LABELS, Evidence


_MODEL_SLOTS = BoundedSemaphore(4)


def _evidence(stop: dict) -> list[Evidence]:
    messages: list[Evidence] = [
        {"record_id": row["record_id"], "source": "machine", "text": row["message"].strip()}
        for row in stop["messages"] if row["message"].strip()
    ]
    notes: list[Evidence] = [
        {"record_id": row["record_id"], "source": "master", "text": row["comment"].strip()}
        for row in stop["notes"] if row["comment"].strip()
    ]
    return messages + notes


def _quote(row: Evidence) -> str:
    speaker = "Станок" if row["source"] == "machine" else "Мастер"
    snippet = row["text"][:180]
    if len(snippet) < len(row["text"]):
        snippet += "…"
    return f'{speaker}: «{snippet.rstrip(".")}».'


def _classify_locally(evidence: list[Evidence]) -> Suggestion:
    machine = [row for row in evidence if row["source"] == "machine"]
    master = [row for row in evidence if row["source"] == "master"]
    combined: set[Category] = set()
    recognized: list[tuple[Evidence, Category]] = []

    for row in evidence:
        category = MODEL.predict(row["text"])
        if category is not None:
            combined.add(category)
            recognized.append((row, category))

    # Compare sources independently before accepting any class.
    source_predictions: list[Category | None] = [
        MODEL.predict(" ".join(row["text"] for row in group)) for group in (machine, master)
    ]
    combined.update(category for category in source_predictions if category is not None)
    if len(combined) > 1:
        first = next((row for row, _ in recognized if row["source"] == "machine"), machine[0] if machine else None)
        second = next((row for row, _ in recognized if row["source"] == "master"), master[0] if master else None)
        quotes = " ".join(_quote(row) for row in (first, second) if row is not None)
        return Suggestion(
            category=None, needs_clarification=True, status="ok",
            explanation=f"Записи указывают на разные причины. {quotes}".strip(),
        )

    machine_category, master_category = source_predictions
    neutral_signals = {"цикл остановлен с панели", "автоматический цикл прерван"}
    if master_category and machine and all(row["text"].casefold().rstrip(".") in neutral_signals for row in machine):
        label = CATEGORY_LABELS[master_category]
        note = next((row for row, cat in recognized if row["source"] == "master" and cat == master_category), master[0])
        return Suggestion(
            category=master_category, needs_clarification=False, status="ok",
            explanation=f"Станок зарегистрировал остановку. По заметке мастера вероятная причина — {label}. "
            f"{_quote(machine[0])} {_quote(note)}",
        )
    if machine_category is None or machine_category != master_category:
        return Suggestion(
            category=None, needs_clarification=True, status="ok",
            explanation="В сообщении станка и заметке мастера недостаточно сведений для общей причины.",
        )

    first = next((row for row, _ in recognized if row["source"] == "machine"), machine[0])
    second = next((row for row, _ in recognized if row["source"] == "master"), master[0])
    label = CATEGORY_LABELS[machine_category]
    return Suggestion(
        category=machine_category, needs_clarification=False, status="ok",
        explanation=f"Обе записи указывают на причину «{label}». {_quote(first)} {_quote(second)}",
    )


def _error(explanation: str) -> Suggestion:
    return Suggestion(
        category=None, needs_clarification=False, status="error",
        explanation=explanation,
    )


def classify_stop(stop: dict) -> Suggestion:
    evidence = _evidence(stop)
    provider = os.environ.get("OEE_CLASSIFIER", "openai").strip().lower()
    if provider == "local":
        suggestion = _classify_locally(evidence)
        suggestion.provider = "local"
        suggestion.model = "Multinomial Naive Bayes"
        return suggestion
    if provider not in {"openai", "ollama"}:
        return _error("Проверьте настройку модели. Причину можно выбрать вручную.")
    if {row["source"] for row in evidence} != {"machine", "master"}:
        return Suggestion(
            category=None, needs_clarification=True, status="ok",
            explanation="Для сопоставления нужны сообщение станка и заметка мастера.",
        )
    if not _MODEL_SLOTS.acquire(blocking=False):
        return _error("Модель занята. Повторите запрос чуть позже или выберите причину вручную.")
    try:
        if provider == "openai":
            return classify_with_openai(evidence)
        return classify_with_ollama(evidence)
    except OpenAIKeyError:
        return _error("Проверьте настройку API-ключа OpenAI на сервере. Причину можно выбрать вручную.")
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in {401, 403}:
            return _error("OpenAI отклонил запрос. Проверьте ключ и доступ проекта к модели. Причину можно выбрать вручную.")
        return _error("Сервис OpenAI недоступен. Повторите запрос позже или выберите причину вручную.")
    except (OSError, ValueError, httpx.HTTPError):
        return _error("Модель не ответила или вернула некорректные данные. Выберите причину вручную или повторите запрос.")
    finally:
        _MODEL_SLOTS.release()
