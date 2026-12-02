#!/usr/bin/env python3
"""Lists the Gemini models your key can call with generateContent.
Usage:  python scripts/list_models.py          (needs GEMINI_API_KEY in this shell)
Then:   $env:GEMINI_MODEL = "<a name from the list>"
"""
import os
import sys

import requests

key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
if not key:
    sys.exit("GEMINI_API_KEY is not set in this shell")
r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": key},
                 params={"pageSize": 200}, timeout=30)
if r.status_code != 200:
    sys.exit(f"HTTP {r.status_code}: {r.text[:400]}")
names = sorted(m["name"].split("/", 1)[1] for m in r.json().get("models", [])
               if "generateContent" in m.get("supportedGenerationMethods", []))
print("Models usable with generateContent:\n  " + "\n  ".join(names))
print("\nTip: names containing 'flash' or 'flash-lite' usually have the most generous free tier.")
