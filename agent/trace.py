from __future__ import annotations

import json
import time
from pathlib import Path


class Trace:
    """Collects a human-readable transcript plus machine-readable JSONL events."""

    def __init__(self, echo: bool = True):
        self.echo = echo
        self.lines: list[str] = []
        self.events: list[dict] = []
        self._t0 = time.monotonic()

    def log(self, tag: str, msg: str, **data) -> None:
        line = f"[{tag}] {msg}"
        self.lines.append(line)
        self.events.append({"t": round(time.monotonic() - self._t0, 3), "tag": tag, "msg": msg, **data})
        if self.echo:
            print(line, flush=True)

    def section(self, title: str) -> None:
        self.raw(f"\n=== {title} ===")

    def raw(self, text: str) -> None:
        self.lines.append(text)
        if self.echo:
            print(text, flush=True)

    def save(self, out_dir: Path) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "transcript.txt").write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        with (out_dir / "trace.jsonl").open("w", encoding="utf-8") as fh:
            for ev in self.events:
                fh.write(json.dumps(ev, default=str, ensure_ascii=False) + "\n")
