"""Прогоняет тексты для публикации (блоки ```text) через предохранители харнесса.

    python scripts/check_listings.py                      # docs/listings.md
    python scripts/check_listings.py docs/instagram.md

Проверяет запрещённые обещания, жаргон и цены не из списка (configs/agency.json).
Длину не проверяет: у бирж свои ограничения, смотреть в форме.
"""
from __future__ import annotations

import dataclasses
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import AgentConfig  # noqa: E402
from harness.guards import check_output  # noqa: E402

EN_BANNED = [
    r"(?<!\w)guarantee\w*",
    r"(?<!\w)(?:more|new)\s+(?:customers|clients|sales)(?!\w)",
    r"(?<!\w)(?:without|no)\s+(?:staff|employees|managers)(?!\w)",
    r"(?<!\w)(?:llm|rag|prompt\w*)(?!\w)",
]


def blocks(md: str) -> list[str]:
    return re.findall(r"```text\n(.*?)```", md, re.S)


def main() -> int:
    cfg = AgentConfig.load(ROOT / "configs" / "agency.json")
    cfg = dataclasses.replace(cfg, max_chars=10_000, banned_patterns=cfg.banned_patterns + EN_BANNED)
    bad = 0
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "listings.md"
    found = blocks(path.read_text(encoding="utf-8"))
    for i, text in enumerate(found, 1):
        # Отрицание «чего не обещаю: новых покупателей» — честная оговорка, а не обещание.
        probe = re.sub(r"(?:Чего не обещаю|What I do not promise)[^\n]*", "", text)
        v = check_output(probe, cfg)
        if not v.ok:
            bad += 1
            print(f"✗ блок {i}: {v.reasons}\n  {text[:100]!r}")
    print(f"Проверено блоков: {len(found)}, с замечаниями: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
