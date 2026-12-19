"""Модель за интерфейсом: живая (Claude API) и сценарная (для тестов кода).

Сценарная модель проверяет КОД харнесса, а не качество ответов.
Качество — только живым прогоном (scripts/run_live.py).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Protocol

# Модель отвечает строго в этой форме; action — структурный признак отказа.
REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "action": {"type": "string", "enum": ["answer", "decline", "handoff"]},
        "note": {"type": "string"},
    },
    "required": ["reply", "action", "note"],
    "additionalProperties": False,
}


@dataclass
class ModelReply:
    reply: str
    action: str           # answer | decline | handoff
    note: str = ""        # пометка для Ильи, клиенту не уходит
    refused: bool = False # модель отказала на уровне API


class Model(Protocol):
    def complete(self, system: str, messages: list[dict]) -> ModelReply: ...


def parse_reply(raw: str) -> ModelReply:
    data = json.loads(raw)
    action = data.get("action")
    if action not in {"answer", "decline", "handoff"} or not isinstance(data.get("reply"), str):
        raise ValueError(f"ответ модели не по схеме: {raw[:200]}")
    return ModelReply(reply=data["reply"], action=action, note=str(data.get("note", "")))


class ScriptedModel:
    """Возвращает заранее заданные ответы. Для проверки кода, не качества."""

    def __init__(self, fn: Callable[[str, list[dict]], dict | str]):
        self.fn = fn
        self.calls = 0

    def complete(self, system: str, messages: list[dict]) -> ModelReply:
        self.calls += 1
        out = self.fn(system, messages)
        return parse_reply(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False))


class ClaudeModel:
    """Claude через официальный SDK. Ключ берётся из окружения или `ant auth login`."""

    def __init__(self, model: str = "claude-opus-5-5", effort: str = "low"):
        import anthropic  # импорт здесь: тестам кода SDK не нужен

        self.client = anthropic.Anthropic()
        self.model = model
        self.effort = effort

    def complete(self, system: str, messages: list[dict]) -> ModelReply:
        resp = self.client.beta.messages.create(
            model=self.model,
            max_tokens=4000,
            system=system,
            messages=messages,
            thinking={"type": "adaptive"},
            output_config={
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": REPLY_SCHEMA},
            },
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            return ModelReply(reply="", action="handoff", note="отказ модели на уровне API", refused=True)
        text = "".join(b.text for b in resp.content if b.type == "text")
        return parse_reply(text)
