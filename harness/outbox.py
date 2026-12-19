"""Очередь черновиков. Отправки здесь нет и не будет: наружу — только после «да» Ильи.

Файл очереди лежит вне git (outbox/ в .gitignore): в нём переписка с людьми.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from .agent import Draft


class Outbox:
    def __init__(self, path: str | Path = "outbox/drafts.jsonl"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _all(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(l) for l in self.path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def _save(self, rows: list[dict]) -> None:
        self.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    def put(self, draft: Draft) -> str:
        rows = self._all()
        row = {"id": uuid.uuid4().hex[:8], "created": time.time(), "approved_by": None, **asdict(draft)}
        rows.append(row)
        self._save(rows)
        return row["id"]

    def pending(self) -> list[dict]:
        return [r for r in self._all() if r["approved_by"] is None]

    def approve(self, draft_id: str, who: str) -> dict:
        """Отметка «да». Сама ничего не отправляет: человек копирует текст и отправляет сам."""
        rows = self._all()
        for r in rows:
            if r["id"] == draft_id:
                if r["status"] == "handoff":
                    raise ValueError("передача человеку — отвечает человек, черновик не утверждается")
                r["approved_by"] = who
                r["approved_at"] = time.time()
                self._save(rows)
                return r
        raise KeyError(draft_id)
