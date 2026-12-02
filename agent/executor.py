"""Executes plan steps with validation, retry/backoff, LLM-guided recovery and a per-tool circuit breaker."""
from __future__ import annotations

import json
import time
from collections import Counter

from .config import Config
from .llm import LLMError
from .planner import REF
from .tools import ToolError
from .trace import Trace


class Skip(Exception):
    def __init__(self, kind: str, reason: str):
        super().__init__(reason)
        self.kind, self.reason = kind, reason


def summarize(tool: str, result: dict) -> str:
    if tool == "web_search":
        eng = f" via {result['engine']}" if result.get("engine") else ""
        note = f" [{result['note']}]" if result.get("note") else ""
        return (f"{len(result['results'])} results{eng}: " + "; ".join(r["url"] for r in result["results"][:3])
                + (" ..." if len(result["results"]) > 3 else "") + note)
    if tool == "fetch_page":
        return f"fetched {len(result['text'])} chars from {result['url']} (title: {result['title'][:60]!r})"
    return f"{result['expression']} = {result['value']}"


class Executor:
    def __init__(self, toolbox, llm, cfg: Config, trace: Trace, sleep=time.sleep):
        self.toolbox, self.llm, self.cfg, self.trace, self._sleep = toolbox, llm, cfg, trace, sleep
        self.results: dict[str, dict] = {}
        self.records: list[dict] = []
        self.evidence: list[dict] = []
        self.tried: set[str] = set()
        self.tool_failures: Counter = Counter()
        self.stats: Counter = Counter()

    # ------------------------------------------------------------------ helpers
    def circuit_open(self, tool: str) -> bool:
        return self.tool_failures[tool] >= self.cfg.circuit_threshold

    def pages_fetched(self) -> int:
        return sum(1 for e in self.evidence if e["kind"] == "page")

    def _add_evidence(self, kind: str, url: str, title: str, text: str) -> None:
        if any(e["kind"] == kind and e["url"] == url for e in self.evidence):
            return
        self.evidence.append({"id": f"e{len(self.evidence) + 1}", "kind": kind, "url": url, "title": title, "text": text})

    def _resolve(self, step: dict) -> tuple[dict, list[str]]:
        """Replace '@sN.url.i' references with concrete, not-yet-fetched URLs."""
        args, alternatives = dict(step["args"]), []
        for k, v in args.items():
            m = REF.match(v) if isinstance(v, str) else None
            if not m:
                continue
            ref, idx = m.group(1), int(m.group(2) or 0)
            res = self.results.get(ref)
            if res is None:
                raise Skip("dependency", f"dependency {ref} has no usable result")
            urls = [r["url"] for r in res.get("results", [])]
            untried = [u for u in urls if u not in self.tried]
            if not untried:
                raise Skip("dedupe", f"all candidate URLs from {ref} were already fetched")
            pick = urls[idx] if idx < len(urls) and urls[idx] not in self.tried else untried[0]
            args[k] = pick
            alternatives = [u for u in untried if u != pick]
        return args, alternatives

    def _ask_fix(self, step, args, err: ToolError, alternatives, attempt) -> dict:
        payload = {"step": {"id": step["id"], "tool": step["tool"], "purpose": step.get("purpose", "")}, "args": args,
                   "error": {"kind": err.kind, "message": str(err)}, "alternatives": alternatives, "attempt": attempt}
        try:
            fix = self.llm.call("fix", payload)
        except (LLMError, Exception) as e:  # a broken recovery oracle must not crash the run
            return {"action": "skip", "reason": f"recovery model unavailable ({e})"}
        if fix.get("action") == "retry" and isinstance(fix.get("args"), dict) and fix["args"]:
            return fix
        return {"action": "skip", "reason": fix.get("reason", "model gave up")}

    # ------------------------------------------------------------------ main entry
    def run_step(self, step: dict, phase: str = "research") -> dict:
        sid, tool = step["id"], step["tool"]
        rec = {"id": sid, "tool": tool, "phase": phase, "purpose": step.get("purpose", ""), "status": "pending",
               "args": step["args"], "attempts": [], "retries": 0, "note": ""}
        self.records.append(rec)
        self.trace.log("STEP", f"{sid} [{tool}] {rec['purpose']}")

        if self.circuit_open(tool):
            return self._skip(rec, "circuit", f"circuit breaker open: {tool} failed {self.tool_failures[tool]} steps in a row")
        try:
            args, alternatives = self._resolve(step)
        except Skip as s:
            return self._skip(rec, s.kind, s.reason)

        while True:
            rec["args"] = args
            if tool == "fetch_page":
                self.tried.add(args.get("url"))
            self.trace.log("CALL", f"{tool}({json.dumps(args)})")
            try:
                result = self.toolbox.call(tool, args)
            except ToolError as err:
                rec["attempts"].append({"args": args, "error": {"kind": err.kind, "message": str(err)}})
                self.trace.log("ERROR", f"{err.kind}: {err}")
                if rec["retries"] >= self.cfg.max_retries:
                    return self._fail(rec, f"{err.kind}: {err} (gave up after {rec['retries']} retries)")
                if err.transient:
                    delay = self.cfg.backoff * 2 ** rec["retries"]
                    rec["retries"] += 1
                    self.stats["retries"] += 1
                    self.trace.log("RETRY", f"transient failure -> retry {rec['retries']}/{self.cfg.max_retries} after {delay:.2f}s backoff")
                    self._sleep(delay)
                    continue
                fix = self._ask_fix(step, args, err, alternatives, rec["retries"])
                if fix["action"] == "retry":
                    rec["retries"] += 1
                    self.stats["fixes"] += 1
                    args = {**args, **fix["args"]}
                    alternatives = [u for u in alternatives if u not in args.values()]
                    self.trace.log("RECOVER", f"{fix.get('reason', 'adjusting args')} -> new args {json.dumps(fix['args'])}")
                    continue
                return self._fail(rec, f"{err.kind}: {err} (no recovery: {fix['reason']})")
            else:
                return self._succeed(rec, tool, result)

    # ------------------------------------------------------------------ outcomes
    def _succeed(self, rec, tool, result):
        rec["status"] = "ok"
        rec["recovered"] = rec["retries"] > 0
        rec["note"] = summarize(tool, result)
        self.results[rec["id"]] = result
        if rec["recovered"]:
            self.stats["recovered_steps"] += 1
        if tool == "web_search":
            for r in result["results"]:
                self._add_evidence("snippet", r["url"], r["title"], r["snippet"])
        elif tool == "fetch_page":
            self._add_evidence("page", result["url"], result["title"], result["text"])
        self.trace.log("OK", rec["note"] + (f"  (recovered after {rec['retries']} retr{'y' if rec['retries'] == 1 else 'ies'})" if rec["recovered"] else ""))
        return rec

    def _fail(self, rec, reason):
        rec["status"], rec["note"] = "failed", reason
        self.tool_failures[rec["tool"]] += 1
        self.stats["failed_steps"] += 1
        self.trace.log("FAIL", f"{rec['id']}: {reason}. Continuing with the remaining steps.")
        return rec

    def _skip(self, rec, kind, reason):
        rec["status"], rec["skip_kind"], rec["note"] = "skipped", kind, reason
        if kind != "dedupe":
            self.stats["failed_steps"] += 1
        self.trace.log("SKIP", f"{rec['id']}: {reason}")
        return rec
