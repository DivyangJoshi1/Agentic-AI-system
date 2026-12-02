"""Regression: on Windows, Path.write_text defaults to cp1252 and crashed on e.g. 'SΛMSUNG'."""
from pathlib import Path

import main
from agent.trace import Trace


def strict_utf8(monkeypatch):
    orig = Path.write_text

    def strict(self, data, encoding=None, **kw):
        assert encoding == "utf-8", f"write_text without encoding='utf-8' for {self}"
        return orig(self, data, encoding=encoding, **kw)
    monkeypatch.setattr(Path, "write_text", strict)


def test_trace_saves_non_latin_text(tmp_path, monkeypatch):
    strict_utf8(monkeypatch)
    t = Trace(echo=False)
    t.log("X", "S\u039bMSUNG \uc0bc\uc131\uc804\uc790")
    t.save(tmp_path)
    assert "S\u039bMSUNG" in (tmp_path / "transcript.txt").read_text(encoding="utf-8")


def test_cli_writes_every_artifact_as_utf8(tmp_path, monkeypatch):
    strict_utf8(monkeypatch)
    assert main.main(["--offline", "--backoff", "0", "--out-dir", str(tmp_path), "Produce a competitive-landscape brief for NimbusNote"]) == 0
    for f in ("report.json", "report.md", "transcript.txt", "trace.jsonl"):
        assert (tmp_path / f).exists()
