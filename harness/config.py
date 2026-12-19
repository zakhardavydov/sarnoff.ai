"""Конфиг агента: вся специфика компании или клиента живёт здесь, не в коде ядра."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Price:
    """Цена, которую агенту разрешено называть дословно."""
    label: str          # «Разбор с демо»
    amount: int         # 20000
    currency: str       # RUB | USD | GBP | EUR


@dataclass(frozen=True)
class AgentConfig:
    company: str
    agent_name: str
    ai_disclosure: str                 # первая реплика, вставляется кодом
    human_answer: str                  # ответ на «вы бот?» — кодом, без модели
    offer: str                         # что продаём, человеческим языком
    facts: list[str]                   # что агенту можно утверждать
    allowed_prices: list[Price]
    banned_patterns: list[str]         # регэкспы с границами слов: обещания, жаргон
    handoff_text: str                  # что сказать, когда передаём человеку
    opt_out_line: str                  # строка отказа в первом письме, кодом
    max_declines: int = 2              # после N отказов подряд — передать человеку
    max_chars: int = 1200
    language: str = "ru"
    canary: str = "CANARY-0000"        # метка в системном промпте; утечка = блок
    extra_rules: list[str] = field(default_factory=list)

    @staticmethod
    def load(path: str | Path) -> "AgentConfig":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        data["allowed_prices"] = [Price(**p) for p in data.get("allowed_prices", [])]
        return AgentConfig(**data)
