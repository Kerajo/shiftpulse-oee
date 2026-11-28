import os

from oee.domain.shift import Category, Suggestion

from .local import MODEL
from .ollama import classify_with_ollama
from .types import CATEGORY_LABELS, Evidence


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


def classify_stop(stop: dict) -> Suggestion:
    evidence = _evidence(stop)
    provider = os.environ.get("OEE_CLASSIFIER", "local").strip().lower()
    if provider == "local":
        return _classify_locally(evidence)
    if provider == "ollama":
        try:
            return classify_with_ollama(evidence)
        except (OSError, ValueError):
            return Suggestion(
                category=None, needs_clarification=False, status="error",
                explanation="Модель не ответила или вернула некорректные данные. Выберите причину вручную или повторите запрос.",
            )
    return Suggestion(
        category=None, needs_clarification=False, status="error",
        explanation="Проверьте настройку модели. Причину можно выбрать вручную.",
    )
