#!/usr/bin/env python3
"""Checks every live dependency separately, so a failure tells you exactly what to fix.
Run from the repo root:  python scripts/preflight.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

results = []


def check(name, fn):
    try:
        detail = fn()
        results.append((True, name, detail or ""))
    except Exception as e:  # noqa: BLE001
        results.append((False, name, f"{type(e).__name__}: {e}"))
    ok, n, d = results[-1]
    print(f"[{'PASS' if ok else 'FAIL'}] {n}" + (f"  -> {d}" if d else ""), flush=True)


def py():
    assert sys.version_info >= (3, 10), f"need Python >= 3.10, have {sys.version.split()[0]}"
    return sys.version.split()[0]


def deps():
    import requests
    return f"requests {requests.__version__}"


def key():
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        if os.getenv(var):
            return f"{var} is set ({os.environ[var][:6]}...)"
    raise AssertionError("no API key found: set GEMINI_API_KEY (or ANTHROPIC_API_KEY) in this shell")


def search():
    from agent.tools import WebSearch
    r = WebSearch(timeout=15).run("Stripe payments company")
    WebSearch().check(r)
    return f"{len(r['results'])} results, first: {r['results'][0]['url']}"


def fetch():
    from agent.tools import FetchPage
    r = FetchPage(timeout=15).run("https://en.wikipedia.org/wiki/Stripe,_Inc.")
    FetchPage().check(r)
    return f"{len(r['text'])} chars, title {r['title'][:50]!r}"


def model():
    from agent.llm import build_llm
    llm = build_llm("auto")
    assert type(llm).__name__ != "MockLLM", "no API key set, so this would only test the mock"
    out = llm.call("fix", {"step": {"id": "s1", "tool": "web_search", "purpose": "t"}, "args": {"query": "a b"},
                           "error": {"kind": "empty", "message": "no results"}, "alternatives": [], "attempt": 0})
    assert "action" in out, f"unexpected reply: {out}"
    return f"{type(llm).__name__} {llm.model} returned valid JSON (action={out['action']})"


check("python version", py)
check("packages installed", deps)
check("API key present", key)
check("live web_search", search)
check("live fetch_page", fetch)
check("live model call (JSON)", model)

failed = [n for ok, n, _ in results if not ok]
print("\nAll live checks passed. Run:  python main.py \"Produce a competitive-landscape brief for <company>\"" if not failed
      else f"\n{len(failed)} check(s) failed: {', '.join(failed)}")
sys.exit(1 if failed else 0)
