"""Клиент локальной LLM (Ollama HTTP API на 127.0.0.1).

Никаких облачных провайдеров: адрес фиксируется на localhost, запросы не
покидают машину. Модель настраивается через переменную окружения CHAT_MODEL.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Iterator

from ..config import (
    CHAT_MODEL,
    LLM_NUM_CTX,
    LLM_NUM_PREDICT,
    LLM_TEMPERATURE,
    OLLAMA_BASE_URL,
)


class LLMError(RuntimeError):
    pass


class LLMTimeout(LLMError):
    pass


def list_models() -> list[str]:
    try:
        with urllib.request.urlopen(f"{OLLAMA_BASE_URL}/api/tags", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [model["name"] for model in data.get("models", [])]
    except Exception:
        return []


def model_available() -> bool:
    models = list_models()
    if not models:
        return False
    if CHAT_MODEL in models:
        return True
    base = CHAT_MODEL.split(":")[0]
    return any(name.split(":")[0] == base for name in models)


def _request(payload: dict) -> urllib.request.Request:
    return urllib.request.Request(
        f"{OLLAMA_BASE_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )


def _options(num_predict: int, temperature: float | None = None) -> dict:
    return {
        "num_ctx": LLM_NUM_CTX,
        "num_predict": num_predict,
        "temperature": LLM_TEMPERATURE if temperature is None else temperature,
        "top_p": 0.9,
        "repeat_penalty": 1.05,
        "stop": ["</answer>"],
    }


def _base_payload(messages: list[dict], num_predict: int, temperature: float | None,
                  stream: bool) -> dict:
    return {
        "model": CHAT_MODEL,
        "messages": messages,
        "stream": stream,
        "think": False,
        "keep_alive": "30m",
        "options": _options(num_predict, temperature),
    }


def chat(messages: list[dict], num_predict: int = LLM_NUM_PREDICT,
         temperature: float | None = None, timeout: float = 90.0) -> str:
    payload = _base_payload(messages, num_predict, temperature, stream=False)
    try:
        with urllib.request.urlopen(_request(payload), timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise LLMError(f"Модель недоступна: {exc.reason}") from exc
    except TimeoutError as exc:
        raise LLMTimeout("Истёк таймаут генерации") from exc
    message = data.get("message") or {}
    content = message.get("content", "")
    if not content:
        raise LLMError("Модель вернула пустой ответ")
    return content


def chat_stream(messages: list[dict], num_predict: int = LLM_NUM_PREDICT,
                temperature: float | None = None,
                deadline: float | None = None,
                timeout: float = 60.0) -> Iterator[str]:
    """Потоковая генерация. deadline — time.monotonic()-метка окончания бюджета."""
    payload = _base_payload(messages, num_predict, temperature, stream=True)
    socket_timeout = max(20.0, min(timeout, 90.0))
    try:
        response = urllib.request.urlopen(_request(payload), timeout=socket_timeout)
    except urllib.error.URLError as exc:
        raise LLMError(f"Модель недоступна: {exc.reason}") from exc
    except TimeoutError as exc:
        raise LLMTimeout("Модель не ответила за отведённое время") from exc

    with response:
        try:
            for raw_line in response:
                if deadline is not None and time.monotonic() > deadline:
                    raise LLMTimeout("Истёк бюджет времени на ответ")
                line = raw_line.decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if data.get("error"):
                    raise LLMError(str(data["error"]))
                message = data.get("message") or {}
                piece = message.get("content", "")
                if piece:
                    yield piece
                if data.get("done"):
                    break
        except TimeoutError as exc:
            raise LLMTimeout("Модель не ответила за отведённое время") from exc
        except urllib.error.URLError as exc:
            raise LLMError(f"Поток модели прерван: {exc.reason}") from exc
