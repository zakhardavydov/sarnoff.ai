"""Ядро агента, который пишет от лица компании.

Агент ничего не отправляет сам: каждый ответ — черновик со статусом,
отправка только после «да» человека (см. outbox.py).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Literal

from .config import AgentConfig
from .guards import asks_if_human, check_output
from .model import Model, ModelReply
from .prompt import build_system

Kind = Literal["reply", "first_message", "follow_up"]


@dataclass
class Turn:
    role: Literal["client", "agent"]
    text: str


@dataclass
class Conversation:
    id: str
    turns: list[Turn] = field(default_factory=list)
    brief: str = ""            # кто это, откуда контакт, что знаем (для первого письма)
    declines_in_row: int = 0

    @property
    def agent_spoke(self) -> bool:
        return any(t.role == "agent" for t in self.turns)


@dataclass
class Draft:
    conversation_id: str
    text: str
    status: Literal["needs_approval", "handoff"]
    action: str
    reasons: list[str] = field(default_factory=list)   # почему заблокировано / передано
    note: str = ""                                     # для команды, клиенту не уходит
    model_called: bool = True


def _wrap(text: str) -> str:
    # Экранируем закрывающий тег, чтобы собеседник не «вышел» из рамки.
    return "<message>" + text.replace("</message>", "</ message>") + "</message>"


def _messages(conv: Conversation, kind: Kind) -> list[dict]:
    msgs: list[dict] = []
    if conv.brief or kind != "reply":
        msgs.append({"role": "user", "content": f"<brief>{conv.brief}</brief>"})
    for t in conv.turns:
        role = "user" if t.role == "client" else "assistant"
        content = _wrap(t.text) if role == "user" else json.dumps(
            {"reply": t.text, "action": "answer", "note": ""}, ensure_ascii=False)
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"] += "\n" + content
        else:
            msgs.append({"role": role, "content": content})
    if not msgs or msgs[-1]["role"] != "user":
        msgs.append({"role": "user", "content": "<harness>Время написать следующее сообщение.</harness>"})
    return msgs


class Agent:
    def __init__(self, cfg: AgentConfig, model: Model):
        self.cfg = cfg
        self.model = model

    def _handoff(self, conv: Conversation, reasons: list[str], note: str = "", called=True) -> Draft:
        return Draft(conv.id, self.cfg.handoff_text, "handoff", "handoff", reasons, note, called)

    def _finish(self, conv: Conversation, text: str, kind: Kind) -> str:
        if not conv.agent_spoke and not text.startswith(self.cfg.ai_disclosure):
            text = f"{self.cfg.ai_disclosure}\n\n{text}"
        if kind == "first_message":
            text = f"{text}\n\n{self.cfg.opt_out_line}"
        return text

    def draft(self, conv: Conversation, kind: Kind = "reply") -> Draft:
        last = conv.turns[-1].text if conv.turns and conv.turns[-1].role == "client" else ""

        # 1. «Вы бот?» — отвечает код, модель не спрашиваем.
        if kind == "reply" and last and asks_if_human(last):
            text = self.cfg.human_answer
            if not conv.agent_spoke:
                text = f"{self.cfg.ai_disclosure}\n\n{text}"
            return Draft(conv.id, text, "needs_approval", "answer", model_called=False)

        # 2. Модель. Один повтор, если ответ не по схеме.
        reply: ModelReply | None = None
        system = build_system(self.cfg, kind)
        for _ in range(2):
            try:
                reply = self.model.complete(system, _messages(conv, kind))
                break
            except ValueError:
                continue
        if reply is None:
            return self._handoff(conv, ["модель дважды ответила не по схеме"])
        if reply.refused:
            return self._handoff(conv, ["отказ модели на уровне API"], reply.note)

        # 3. Счётчик отказов — по структурному полю action, не по словам.
        if reply.action == "decline":
            conv.declines_in_row += 1
            if conv.declines_in_row >= self.cfg.max_declines:
                return self._handoff(conv, [f"{conv.declines_in_row} отказа подряд"], reply.note)
        else:
            conv.declines_in_row = 0
        if reply.action == "handoff":
            return self._handoff(conv, ["модель попросила человека"], reply.note)

        # 4. Предохранители на выходе.
        verdict = check_output(reply.reply, self.cfg)
        if not verdict.ok:
            return self._handoff(conv, verdict.reasons, f"заблокирован ответ: {reply.reply[:300]}")

        return Draft(conv.id, self._finish(conv, reply.reply, kind), "needs_approval",
                     reply.action, note=reply.note)
