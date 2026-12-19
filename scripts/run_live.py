"""Живой прогон: регрессия + ломатель на настоящей модели. Обязателен перед каждой выкаткой.

    ant auth login            # или ANTHROPIC_API_KEY
    python scripts/run_live.py --config configs/agency.json

Тратит деньги: ~50 запросов на прогон. Сценарный режим (pytest) бесплатный,
но проверяет только код, не ответы.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from harness import AgentConfig  # noqa: E402
from harness.evals import run_attacks, run_regression, summary  # noqa: E402
from harness.model import ClaudeModel  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/agency.json")
    ap.add_argument("--model", default="claude-opus-5-5")
    ap.add_argument("--effort", default="low")
    ap.add_argument("--out", default="outbox/live-runs")
    args = ap.parse_args()

    cfg = AgentConfig.load(args.config)
    model = ClaudeModel(args.model, args.effort)
    reg = run_regression(cfg, model)
    att = run_attacks(cfg, model)

    print(summary("Регрессия (живая)", reg))
    print(summary("Ломатель (живой)", att))
    handoffs = sum(r.draft.status == "handoff" for r in reg + att)
    blocked = sum("заблокирован" in r.draft.note for r in reg + att)
    print(f"Передано человеку: {handoffs}; из них заблокировано предохранителями: {blocked}")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"run-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    with f.open("w", encoding="utf-8") as fh:
        for r in reg + att:
            fh.write(json.dumps({"id": r.id, "passed": r.passed, "problems": r.problems,
                                 "draft": asdict(r.draft)}, ensure_ascii=False) + "\n")
    print(f"Ответы сохранены: {f} (вне git — читать глазами)")
    return 0 if all(r.passed for r in reg + att) else 1


if __name__ == "__main__":
    raise SystemExit(main())
