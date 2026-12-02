"""Grounding self-check and report assembly/rendering."""
from __future__ import annotations

import re
import time

NUM = re.compile(r"\d+(?:\.\d+)?")


def verify_findings(findings: list[dict], evidence: list[dict]) -> dict:
    """Agent self-evaluation: a finding is 'grounded' only if it cites a real evidence item and every
    number in the claim literally appears in that item's text."""
    by_id = {e["id"]: e for e in evidence}
    grounded, ungrounded = [], []
    for f in findings:
        ev = by_id.get(f.get("source_id"))
        if ev is None:
            ungrounded.append({**f, "why": "cites unknown source id"})
            continue
        text = ev["text"].replace(",", "")
        missing = [n for n in NUM.findall(str(f.get("claim", "")).replace(",", "")) if n not in text]
        (ungrounded if missing else grounded).append({**f, "why": f"numbers not in source: {missing}"} if missing else f)
    total = len(findings)
    return {"grounded": grounded, "ungrounded": ungrounded, "score": round(len(grounded) / total, 2) if total else None}


def build_report(goal, status, company, plan, records, metrics, brief, grounding, evidence, stats, assumptions, elapsed, error=None):
    return {
        "goal": goal, "status": status, "company": company, "assumptions": assumptions,
        "summary": brief.get("summary") if brief else None,
        "target": brief.get("target") if brief else None,
        "competitors": brief.get("competitors", []) if brief else [],
        "metrics": metrics,
        "findings": grounding["grounded"] if grounding else [],
        "unverified_findings": grounding["ungrounded"] if grounding else [],
        "caveats": brief.get("caveats", []) if brief else [],
        "grounding_score": grounding["score"] if grounding else None,
        "plan": plan,
        "execution": [{k: r.get(k) for k in ("id", "tool", "phase", "status", "args", "retries", "recovered", "note", "attempts")} for r in records],
        "sources": [{"id": e["id"], "kind": e["kind"], "url": e["url"], "title": e["title"]} for e in evidence],
        "stats": {**stats, "elapsed_seconds": round(elapsed, 2)},
        "error": error,
    }


def render_markdown(r: dict) -> str:
    L = [f"# Competitive brief: {r.get('company') or 'n/a'}", "", f"**Goal:** {r['goal']}  ", f"**Status:** `{r['status']}`  "
         f"**Grounding score:** {r['grounding_score'] if r['grounding_score'] is not None else 'n/a'}", ""]
    if r.get("error"):
        L += [f"> **Error:** {r['error']}", ""]
    if r.get("clarification_question"):
        L += [f"> **The agent needs clarification before acting:** {r['clarification_question']}", ""]
    if r.get("summary"):
        L += ["## Summary", r["summary"], ""]
    if r["competitors"]:
        L += ["## Competitors", *[f"- **{c['name']}** - {c['positioning']} [{', '.join(c['source_ids'])}]" for c in r["competitors"]], ""]
    if r["metrics"]:
        L += ["## Derived metrics (calculator tool)", "| Metric | Expression | Value |", "|---|---|---|",
              *[f"| {m['label']} | `{m['expression']}` | {m['value']:.2f} |" for m in r["metrics"]], ""]
    if r["findings"]:
        L += ["## Findings (each verified against its cited source)", *[f"- {f['claim']} [{f['source_id']}]" for f in r["findings"]], ""]
    if r["unverified_findings"]:
        L += ["## Unverified findings (dropped from the brief)", *[f"- {f['claim']} [{f.get('source_id')}] - {f['why']}" for f in r["unverified_findings"]], ""]
    if r["caveats"]:
        L += ["## Caveats / limitations", *[f"- {c}" for c in r["caveats"]], ""]
    L += ["## What the agent did", "| Step | Tool | Status | Retries | Note |", "|---|---|---|---|---|"]
    for s in r["execution"]:
        L.append(f"| {s['id']} | {s['tool']} | {s['status']} | {s['retries']} | {str(s['note']).replace('|', '/')[:110]} |")
    L += ["", f"Stats: {r['stats']}", "", "## Sources", *[f"- [{s['id']}] ({s['kind']}) {s['title']} - {s['url']}" for s in r["sources"]]]
    if r["assumptions"]:
        L += ["", "## Assumptions", *[f"- {a}" for a in r["assumptions"]]]
    return "\n".join(L) + "\n"
