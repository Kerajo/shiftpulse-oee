import json
import os
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel

from oee.domain.shift import Suggestion

from .structured import INSTRUCTIONS, ModelResponse, grounded_suggestion
from .types import Evidence


class OpenAIKeyError(ValueError):
    """The server has no usable OpenAI credential."""


def _api_key() -> str:
    path = os.environ.get("OPENAI_API_KEY_FILE")
    if path:
        try:
            key = Path(path).read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeError, ValueError):
            raise OpenAIKeyError from None
    else:
        key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise OpenAIKeyError
    return key


class OutputText(BaseModel):
    type: Literal["output_text"]
    text: str


class AssistantMessage(BaseModel):
    role: Literal["assistant"]
    status: Literal["completed"]
    content: list[OutputText]


class CompletedResponse(BaseModel):
    status: Literal["completed"]
    model: str
    output: list[dict]


def classify_with_openai(evidence: list[Evidence]) -> Suggestion:
    key = _api_key()
    response = httpx.post(
        "https://api.openai.com/v1/responses",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": os.getenv("OPENAI_MODEL") or "gpt-6-luna",
            "store": False,
            "instructions": INSTRUCTIONS,
            "input": json.dumps(evidence, ensure_ascii=False),
            "reasoning": {"effort": "low"},
            "max_output_tokens": 2000,
            "text": {"format": {
                "type": "json_schema", "name": "downtime_reason",
                "strict": True, "schema": ModelResponse.model_json_schema(),
            }},
        },
        timeout=15.0,
        follow_redirects=False,
    )
    response.raise_for_status()
    reply = CompletedResponse.model_validate_json(response.content)
    messages = [item for item in reply.output if item.get("type") == "message" and item.get("phase") != "commentary"]
    if len(messages) != 1:
        raise ValueError("Expected one final answer from OpenAI")
    final = AssistantMessage.model_validate(messages[0])
    suggestion = grounded_suggestion("".join(part.text for part in final.content), evidence)
    suggestion.provider = "openai"
    suggestion.model = reply.model
    return suggestion
