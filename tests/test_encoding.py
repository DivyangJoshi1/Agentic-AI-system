import pathlib

from agent.trace import Trace


def test_outputs_survive_a_cp1252_default_encoding(tmp_path, monkeypatch):
    """Regression: on Windows the default file encoding is cp1252 and live data contained 'Λ' (SΛMSUNG)."""
    orig = pathlib.Path.write_text
    monkeypatch.setattr(pathlib.Path, "write_text", lambda self, data, encoding=None, **kw: orig(self, data, encoding=encoding or "cp1252", **kw))
    t = Trace(echo=False)
    t.raw("SΛMSUNG 삼성전자")
    t.save(tmp_path)
    assert "삼성전자" in (tmp_path / "transcript.txt").read_text(encoding="utf-8")
