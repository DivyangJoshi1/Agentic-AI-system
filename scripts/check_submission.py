#!/usr/bin/env python3
"""Pre-submission checker. Run from the repo root:  python scripts/check_submission.py
Verifies deliverables exist, classifies every run in runs/ as LIVE or OFFLINE/MOCK, and scans for leaked keys."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
problems, warnings = [], []


def ok(msg): print(f"[ OK ] {msg}")
def bad(msg): problems.append(msg); print(f"[FAIL] {msg}")
def warn(msg): warnings.append(msg); print(f"[WARN] {msg}")


print("== Deliverables ==")
for path, what in [("README.md", "README with setup/run"), ("WRITEUP.md", "one-page write-up"),
                   ("docs/architecture.png", "architecture diagram (image)"), ("main.py", "entry point"),
                   ("requirements.txt", "requirements"), ("tests", "tests folder")]:
    (ok if (root / path).exists() else bad)(f"{what}: {path}")
words = len((root / "WRITEUP.md").read_text(encoding="utf-8", errors="replace").split()) if (root / "WRITEUP.md").exists() else 0
(ok if 0 < words <= 650 else warn)(f"write-up length: {words} words (aim for about 1 page, <= ~600)")

print("\n== Runs ==")
live, failed_live = [], []
for d in sorted(p for p in (root / "runs").iterdir() if p.is_dir()):
    files = {f: (d / f).exists() for f in ("report.json", "report.md", "transcript.txt", "trace.jsonl")}
    if not all(files.values()):
        bad(f"{d.name}: missing {[f for f, e in files.items() if not e]}")
        continue
    first = (d / "transcript.txt").read_text(encoding="utf-8", errors="replace").splitlines()[0]
    is_live = ("GeminiLLM" in first or "AnthropicLLM" in first) and ("tools=live" in first)
    if "MockLLM" in first and "tools=live" in first:
        warn(f"{d.name}: live tools but MockLLM (no API key was set). Re-run it with a key or delete the folder")
    rep = json.loads((d / "report.json").read_text(encoding="utf-8", errors="replace"))
    inj = re.search(r"inject_failure=(\S+)", first)
    inj = inj.group(1) if inj else "?"
    kind = "LIVE   " if is_live else "NOT-LIVE"
    print(f"[{kind}] {d.name}: status={rep['status']} grounding={rep['grounding_score']} faults={inj} "
          f"findings={len(rep.get('findings', []))} unverified={len(rep.get('unverified_findings', []))} "
          f"stats={ {k: v for k, v in rep['stats'].items() if k != 'elapsed_seconds'} }")
    if is_live:
        live.append((d.name, inj, rep))
        if rep["status"] in ("failed",):
            failed_live.append(d.name)
if live:
    print("\nMarkdown table of live runs (paste into README):")
    print("| Run folder | Faults injected | Status | Grounding | Recovered steps | Retries | Failed steps |\n|---|---|---|---|---|---|---|")
    for name, inj, rep in live:
        st = rep["stats"]
        print(f"| `{name}` | {inj} | {rep['status']} | {rep['grounding_score']} | {st.get('recovered_steps', 0)} | {st.get('retries', 0)} | {st.get('failed_steps', 0)} |")
    print()
if len(live) < 2:
    bad(f"need at least 2 LIVE runs for submission (found {len(live)})")
else:
    ok(f"{len(live)} live run(s) found")
if live and not any(inj != "none" for _, inj, _ in live):
    bad("no LIVE run with --inject-failure (the brief requires one deliberately induced failure)")
elif live:
    ok("a live run with an induced failure exists")
for n in failed_live:
    bad(f"live run {n} has status 'failed'; re-run or investigate before submitting")
if any(r["status"] == "partial" and i == "none" for _, i, r in live):
    warn("a live run without induced faults ended 'partial': read its caveats and mention them in the write-up")
if any((r["grounding_score"] or 1) < 0.8 for _, _, r in live):
    warn("a live run has grounding score < 0.8: mention it honestly in the write-up")
if not (root / "runs").exists() or not any((root / "runs").iterdir()):
    bad("runs/ is empty")

print("\n== README honesty ==")
readme = (root / "README.md").read_text(encoding="utf-8", errors="replace")
if live and "run4_ambiguous_goal.md" in readme and "offline" in readme.lower():
    warn("README sample-runs table still lists only the OFFLINE runs: add your live runs to it")

print("\n== Secrets / junk ==")
pat = re.compile(r"(AIza[0-9A-Za-z_\-]{20,}|AQ\.[0-9A-Za-z_\-]{20,}|sk-ant-[0-9A-Za-z_\-]{10,})")
leaks = [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and ".venv" not in p.parts
         and p.suffix in {".py", ".md", ".txt", ".json", ".jsonl", ".svg", ".ps1"} and pat.search(p.read_text(encoding="utf-8", errors="ignore"))]
(bad if leaks else ok)(f"API key pattern found in: {leaks}" if leaks else "no API keys found in files")
(warn if (root / ".venv").exists() else ok)(".venv present: delete it (Remove-Item -Recurse -Force .\\.venv) before zipping" if (root / ".venv").exists() else "no .venv folder")

print(f"\n{len(problems)} problem(s), {len(warnings)} warning(s).")
sys.exit(1 if problems else 0)
