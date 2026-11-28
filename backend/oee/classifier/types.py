from typing import Literal, TypedDict

from oee.domain.shift import Category

CATEGORY_LABELS: dict[Category, str] = {
    "breakdown": "поломка",
    "changeover": "переналадка",
    "material": "ожидание сырья",
    "other": "иное",
}


class Evidence(TypedDict):
    record_id: str
    source: Literal["machine", "master"]
    text: str
