import main


def test_auto_llm_without_key_refuses_instead_of_using_mock(monkeypatch, capsys, tmp_path):
    for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    rc = main.main(["--out-dir", str(tmp_path), "Produce a competitive-landscape brief for Stripe"])
    assert rc == 2
    assert "no GEMINI_API_KEY" in capsys.readouterr().err
    assert not any(tmp_path.iterdir())          # nothing was run or written
