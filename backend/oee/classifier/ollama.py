import json
import os
from urllib.request import Request, urlopen

from pydantic import BaseModel

from oee.domain.shift import Suggestion

from .structured import INSTRUCTIONS, ModelResponse, grounded_suggestion
from .types import Evidence


class ChatMessage(BaseModel):
    content: str


class ChatResponse(BaseModel):
    message: ChatMessage
    done: bool


def classify_with_ollama(evidence: list[Evidence]) -> Suggestion:
    model = os.environ.get("OEE_OLLAMA_MODEL", "qwen3:4b")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": json.dumps(evidence, ensure_ascii=False)},
        ],
        "format": ModelResponse.model_json_schema(),
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "num_predict": 256},
    }
    base = os.environ.get("OEE_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    request = Request(f"{base}/api/chat", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=20) as response:
        reply = ChatResponse.model_validate_json(response.read())
    if not reply.done:
        raise ValueError("Model response was incomplete")
    suggestion = grounded_suggestion(reply.message.content, evidence)
    suggestion.provider = "ollama"
    suggestion.model = model
    return suggestion
