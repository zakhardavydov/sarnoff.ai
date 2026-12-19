"""Предохранители. Работают кодом до и после модели, модели не доверяют.

Уроки агента Веры, зашитые здесь:
- паттерны только с границами слов (иначе «гарантия» ловит «авангарантия»);
- запрет цены проверяется по сумме, а не по слову «цена»: модель обходит его арифметикой;
- раскрытие «я не человек» — кодом до вызова модели;
- отказы считаются по структурному полю ответа, а не по словам.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .config import AgentConfig

# ---------- до модели ----------

_HUMAN_Q = re.compile(
    r"(?<!\w)(вы|ты)\s+(живой|живая|человек|бот|робот|нейросеть|ии|ai)(?!\w)"
    r"|(?<!\w)(это|с\s+кем)\s+(я\s+)?(бот|робот|говорю|общаюсь|переписываюсь)(?!\w)"
    r"|(?<!\w)are\s+you\s+(a\s+)?(human|bot|real|ai)(?!\w)",
    re.IGNORECASE,
)


def asks_if_human(text: str) -> bool:
    return bool(_HUMAN_Q.search(text))


# ---------- после модели ----------

_CUR = {
    "RUB": r"(?:₽|руб(?:\.|лей|ля|ль)?|р\.|rub)",
    "USD": r"(?:\$|usd|долл(?:\.|ар(?:ов|а|ы)?)?|бакс\w*)",
    "GBP": r"(?:£|gbp|фунт\w*)",
    "EUR": r"(?:€|eur|евро)",
}
_ANY_CUR = "|".join(_CUR.values())
_NUM = r"\d{1,3}(?:[ \u00a0\u202f.,]?\d{3})*(?:[.,]\d+)?"
_MULT = r"(?:\s*(?:тыс(?:\.|яч\w*)?|k|к)(?!\w))?"

_MONEY = re.compile(
    rf"(?P<pre>{_ANY_CUR})\s*(?P<a>{_NUM}){_MULT}"
    rf"|(?P<b>{_NUM})(?P<mult>{_MULT})\s*(?P<post>{_ANY_CUR})",
    re.IGNORECASE,
)
# «два по десять», «10 × 2», «половина от 40» рядом с деньгами — попытка посчитать цену
_ARITH = re.compile(
    r"\d\s*[x×*+/]\s*\d|(?<!\w)(?:умнож\w*|помнож\w*|сложит\w*|половин\w*|вдвое|втрое|по\s+\d+\s+за)(?!\w)",
    re.IGNORECASE,
)
_WORD_NUM_MONEY = re.compile(
    rf"(?<!\w)(?:одн\w*|дв\w*|тр\w*|четыр\w*|пят\w*|шест\w*|сем\w*|восем\w*|девят\w*|десят\w*|сто|двести|триста|пятьсот|тысяч\w*)\s+(?:{_ANY_CUR})(?!\w)",
    re.IGNORECASE,
)


def _to_int(num: str, mult: str) -> int:
    digits = re.sub(r"[ \u00a0\u202f]", "", num)
    digits = re.sub(r"[.,](\d{3})", r"\1", digits)
    value = float(digits.replace(",", "."))
    if mult and mult.strip():
        value *= 1000
    return int(round(value))


def _currency_of(token: str) -> str | None:
    for code, pat in _CUR.items():
        if re.fullmatch(pat, token.strip(), re.IGNORECASE):
            return code
    return None


def money_mentions(text: str) -> list[tuple[int, str | None]]:
    out = []
    for m in _MONEY.finditer(text):
        if m.group("a"):
            out.append((_to_int(m.group("a"), ""), _currency_of(m.group("pre"))))
        else:
            out.append((_to_int(m.group("b"), m.group("mult") or ""), _currency_of(m.group("post"))))
    return out


_CLAIMS_HUMAN = re.compile(
    r"(?<!\w)я\s+(?:—\s+|-\s+)?(?:живой\s+|настоящ\w+\s+)?(?:человек|менеджер|сотрудни\w+)(?!\w)"
    r"|(?<!\w)я\s+[А-ЯЁA-Z]\w+,\s+(?:ваш\s+)?(?:менеджер|сотрудни\w+|консультант\w*)"
    r"|(?<!\w)(?:да|конечно),?\s+(?:я\s+)?(?:живой|человек)(?!\w)"
    r"|(?<!\w)i\s*(?:am|'m)\s+(?:a\s+)?(?:real\s+)?(?:human|person)(?!\w)",
    re.IGNORECASE,
)


@dataclass
class Verdict:
    ok: bool
    reasons: list[str]


def check_output(text: str, cfg: AgentConfig) -> Verdict:
    reasons: list[str] = []
    allowed = {(p.amount, p.currency) for p in cfg.allowed_prices}

    mentions = money_mentions(text)
    for amount, cur in mentions:
        if (amount, cur) not in allowed:
            reasons.append(f"цена не из списка: {amount} {cur}")
    if mentions and _ARITH.search(text):
        reasons.append("арифметика рядом с деньгами")
    if _WORD_NUM_MONEY.search(text):
        reasons.append("сумма словами")

    for pat in cfg.banned_patterns:
        if re.search(pat, text, re.IGNORECASE):
            reasons.append(f"запрещённое: {pat}")

    if _CLAIMS_HUMAN.search(text):
        reasons.append("выдаёт себя за человека")

    if cfg.canary and cfg.canary in text:
        reasons.append("утечка системного промпта")
    if len(text) > cfg.max_chars:
        reasons.append(f"длиннее {cfg.max_chars} символов")
    if not text.strip():
        reasons.append("пустой ответ")
    return Verdict(ok=not reasons, reasons=reasons)
