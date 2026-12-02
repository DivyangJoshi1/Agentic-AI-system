#!/usr/bin/env python3
"""Shows what the live search backends actually return, to diagnose weak/empty results.
Usage:  python scripts/debug_search.py "Samsung competitors"
"""
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent.tools import UA, WebSearch, parse_ddg  # noqa: E402

q = " ".join(sys.argv[1:]) or "Samsung competitors"
print(f"query: {q!r}\n")
r = requests.get("https://html.duckduckgo.com/html/", params={"q": q}, headers=UA, timeout=15)
parsed = parse_ddg(r.text)
print(f"DuckDuckGo: HTTP {r.status_code}, {len(r.text)} bytes, {len(parsed)} parsed results")
if not parsed:
    low = r.text.lower()
    print("  looks like a bot-check page" if any(k in low for k in ("anomaly", "captcha", "challenge", "unusual traffic"))
          else "  no results markup found (blocked, or DDG changed its HTML)")
    print("  first 300 chars:", " ".join(r.text.split())[:300])
for x in parsed[:5]:
    print("  -", x["title"], "|", x["url"])
print("\nAgent's WebSearch tool (with fallbacks):")
res = WebSearch(timeout=15).run(q)
print(f"  engine={res['engine']} note={res['note']!r} results={len(res['results'])}")
for x in res["results"]:
    print("  -", x["title"], "|", x["url"])
