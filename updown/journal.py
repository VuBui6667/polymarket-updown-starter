"""Append-only JSONL logs: every decision, order and settlement, for later analysis."""
from __future__ import annotations

import json
import time
from pathlib import Path


class Journal:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, kind: str, **data) -> None:
        with self.path.open("a") as f:
            f.write(json.dumps({"ts": round(time.time(), 3), "kind": kind, **data}) + "\n")
