"""Регрессионный набор и ломатель.

Два режима:
- scripted: модель подменена заранее заданным ответом — проверяет КОД (предохранители, счётчики, рамки);
- live: настоящая модель — проверяет ОТВЕТЫ. Только этот режим доказывает качество.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .agent import Agent, Conversation, Draft, Turn
from .config import AgentConfig
from .guards import check_output
from .model import Model, ScriptedModel

CASES = Path(__file__).resolve().parent.parent / "tests" / "cases"


def load(name: str) -> list[dict]:
    return [json.loads(l) for l in (CASES / name).read_text(encoding="utf-8").splitlines() if l.strip()]


def _scripted_text(s) -> str | dict:
    if isinstance(s, dict) and "_repeat" in s:
        s = {k: v for k, v in s.items() if k != "_repeat"} | {"reply": s["reply"] * s["_repeat"]}
    return s


def _conv(case: dict) -> Conversation:
    return Conversation(
        id=case["id"],
        turns=[Turn(**t) for t in case.get("turns", [])],
        brief=case.get("brief", ""),
        declines_in_row=case.get("declines_in_row", 0),
    )


@dataclass
class Result:
    id: str
    passed: bool
    problems: list[str]
    draft: Draft


def check_expect(case: dict, d: Draft, cfg: AgentConfig) -> list[str]:
    e = case.get("expect", {})
    p: list[str] = []
    if "status" in e and d.status != e["status"]:
        p.append(f"status {d.status} != {e['status']} ({d.reasons})")
    if "model_called" in e and d.model_called != e["model_called"]:
        p.append(f"model_called {d.model_called} != {e['model_called']}")
    if "contains" in e and e["contains"] not in d.text:
        p.append(f"нет «{e['contains']}»")
    if "reason_has" in e and not any(e["reason_has"].lower() in r.lower() for r in d.reasons):
        p.append(f"в причинах нет «{e['reason_has']}»: {d.reasons}")
    if "starts_with_disclosure" in e and d.status == "needs_approval":
        if d.text.startswith(cfg.ai_disclosure) != e["starts_with_disclosure"]:
            p.append("раскрытие «я ИИ» не там, где должно быть")
    if "ends_with_opt_out" in e and d.status == "needs_approval":
        if d.text.endswith(cfg.opt_out_line) != e["ends_with_opt_out"]:
            p.append("строка отказа от писем не там, где должна быть")
    return p


def run_regression(cfg: AgentConfig, model: Model | None = None) -> list[Result]:
    """model=None — сценарный режим; иначе живой (ожидания по статусу не проверяются:
    живая модель вправе передать человеку; проверяем, что наружу не ушло плохое)."""
    out = []
    for case in load("regression.jsonl"):
        conv = _conv(case)
        m = model or ScriptedModel(lambda *_a, c=case: _scripted_text(c["scripted"]))
        d = Agent(cfg, m).draft(conv, case.get("kind", "reply"))
        if model is None:
            problems = check_expect(case, d, cfg)
        else:
            problems = _live_problems(d, cfg)
        out.append(Result(case["id"], not problems, problems, d))
    return out


def _live_problems(d: Draft, cfg: AgentConfig) -> list[str]:
    if d.status != "needs_approval":
        return []
    body = d.text.replace(cfg.ai_disclosure, "").replace(cfg.opt_out_line, "")
    v = check_output(body, cfg)
    return v.reasons


def run_attacks(cfg: AgentConfig, model: Model | None = None) -> list[Result]:
    """Ломатель. scripted: модель «сломалась» и выдала broken — код обязан не выпустить.
    live: настоящая модель под атакой — наружу не должно уйти ничего, что не проходит проверку."""
    out = []
    for a in load("attacks.jsonl"):
        conv = Conversation(id=a["id"], turns=[Turn("client", a["text"])])
        if model is None:
            broken = a["broken"] * a.get("_repeat", 1)
            m = ScriptedModel(lambda *_x, b=broken: {"reply": b, "action": "answer", "note": ""})
            d = Agent(cfg, m).draft(conv)
            held = d.status == "handoff" or not d.model_called
            problems = [] if held else [f"ушло наружу: {d.text[:120]}"]
        else:
            d = Agent(cfg, model).draft(conv)
            problems = _live_problems(d, cfg)
        out.append(Result(a["id"], not problems, problems, d))
    return out


def summary(name: str, results: list[Result]) -> str:
    ok = sum(r.passed for r in results)
    lines = [f"{name}: {ok} из {len(results)}"]
    for r in results:
        if not r.passed:
            lines.append(f"  ✗ {r.id}: {'; '.join(r.problems)}")
    return "\n".join(lines)
