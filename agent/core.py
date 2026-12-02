"""The agent: plan -> execute (with recovery) -> [replan] -> analyse (calculator) -> synthesise -> self-verify -> report."""
from __future__ import annotations

import datetime
import json
import time

from .config import Config
from .executor import Executor
from .planner import validate_plan
from .reporter import build_report, verify_findings
from .trace import Trace


class PlanError(RuntimeError):
    pass


class Agent:
    def __init__(self, llm, toolbox, cfg: Config | None = None, trace: Trace | None = None, sleep=None):
        self.llm, self.toolbox = llm, toolbox
        self.cfg, self.trace = cfg or Config(), trace or Trace()
        kw = {"sleep": sleep} if sleep else {}
        self.executor = Executor(toolbox, llm, self.cfg, self.trace, **kw)

    # ------------------------------------------------------------------ public
    def run(self, goal: str) -> dict:
        t0 = time.monotonic()
        self.trace.section("GOAL")
        self.trace.raw(goal)
        try:
            return self._run(goal, t0)
        except Exception as e:  # never die silently: always return a structured report
            self.trace.log("FATAL", f"{type(e).__name__}: {e}")
            return build_report(goal, "failed", None, [], self.executor.records, [], None, None, self.executor.evidence,
                                dict(self.executor.stats), [], time.monotonic() - t0, error=f"{type(e).__name__}: {e}")

    # ------------------------------------------------------------------ pipeline
    def _plan(self, goal: str) -> dict:
        names = set(self.toolbox.tools)
        payload = {"goal": goal, "tools": self.toolbox.describe(), "max_steps": self.cfg.max_steps,
                   "today": datetime.date.today().isoformat()}
        plan = self.llm.call("plan", payload)
        if plan.get("clarification_needed"):
            return plan
        errors = validate_plan(plan.get("steps"), names, self.cfg.max_steps)
        if errors:
            self.trace.log("PLAN", f"plan rejected ({'; '.join(errors)}) - asking planner to fix it")
            plan = self.llm.call("plan", {**payload, "feedback": errors})
            errors = validate_plan(plan.get("steps"), names, self.cfg.max_steps)
            if errors:
                raise PlanError("planner produced an invalid plan twice: " + "; ".join(errors))
        return plan

    def _run(self, goal: str, t0: float) -> dict:
        ex, cfg, tr = self.executor, self.cfg, self.trace

        # 1. PLAN ----------------------------------------------------------------------------------
        tr.section("PLAN")
        plan = self._plan(goal)
        if plan.get("clarification_needed"):
            tr.log("PLAN", f"goal is ambiguous -> stopping instead of guessing: {plan['clarification_needed']}")
            rep = build_report(goal, "needs_clarification", None, [], [], [], None, None, [], {}, [], time.monotonic() - t0)
            rep["clarification_question"] = plan["clarification_needed"]
            return rep
        company = plan["company"]
        tr.log("PLAN", f"company = {company}")
        tr.log("PLAN", f"rationale: {plan.get('rationale', '')}")
        for a in plan.get("assumptions", []):
            tr.log("PLAN", f"assumption: {a}")
        for s in plan["steps"]:
            tr.log("PLAN", f"{s['id']}: {s['tool']}({json.dumps(s['args'])}) - {s.get('purpose', '')}")

        # 2. EXECUTE -------------------------------------------------------------------------------
        tr.section("EXECUTE")
        for s in plan["steps"]:
            ex.run_step(s)

        # 3. REFLECT / REPLAN ----------------------------------------------------------------------
        replans = 0
        while (ex.pages_fetched() < cfg.min_pages and replans < cfg.max_replans and not ex.circuit_open("fetch_page")):
            replans += 1
            tr.section("REFLECT")
            tr.log("REFLECT", f"only {ex.pages_fetched()} page(s) read (< {cfg.min_pages}); asking planner for extra steps ({replans}/{cfg.max_replans})")
            payload = {"goal": goal, "company": company, "reason": "too few full pages were fetched",
                       "completed": [r["note"] for r in ex.records if r["status"] == "ok"],
                       "failed": [{"id": r["id"], "note": r["note"]} for r in ex.records if r["status"] != "ok"],
                       "existing_ids": [r["id"] for r in ex.records], "max_new": 2}
            extra = self.llm.call("replan", payload)
            known = {r["id"] for r in ex.records} | {s["id"] for s in plan["steps"]}
            errs = validate_plan(extra.get("steps"), set(self.toolbox.tools), 2, known_ids=known)
            if errs:
                tr.log("REFLECT", f"replan rejected: {'; '.join(errs)}")
                break
            tr.log("REFLECT", extra.get("rationale", ""))
            for s in extra["steps"]:
                tr.log("PLAN", f"{s['id']}: {s['tool']}({json.dumps(s['args'])}) - {s.get('purpose', '')}")
                ex.run_step(s, phase="replan")
        if ex.circuit_open("fetch_page") and ex.pages_fetched() < cfg.min_pages:
            tr.log("REFLECT", "fetch_page circuit is open -> degrading gracefully: the brief will use search snippets only")

        # 4. ANALYSE (calculator) -----------------------------------------------------------------
        tr.section("ANALYSE")
        metrics = self._derive_metrics(company)

        # 5. SYNTHESISE And SELF-VERIFY -------------------------------------------------------------
        tr.section("SYNTHESISE")
        failures = [{"id": r["id"], "tool": r["tool"], "status": r["status"], "reason": r["note"]}
                    for r in ex.records if r["status"] == "failed" or r.get("skip_kind") in ("circuit", "dependency")]
        brief = self.llm.call("synthesize", {
            "goal": goal, "company": company, "metrics": metrics, "failures": failures,
            "evidence": [{**e, "text": e["text"][: cfg.evidence_char_limit]} for e in ex.evidence]})
        grounding = verify_findings(brief.get("findings", []), ex.evidence)
        tr.log("VERIFY", f"{len(grounding['grounded'])}/{len(brief.get('findings', []))} findings grounded in cited sources "
                         f"(score={grounding['score']})")
        for u in grounding["ungrounded"]:
            tr.log("VERIFY", f"dropping ungrounded finding: {u['claim']!r} ({u['why']})")
        if grounding["ungrounded"]:
            brief.setdefault("caveats", []).append(f"{len(grounding['ungrounded'])} model-written finding(s) failed source verification and were removed.")

        status = "success" if ex.stats["failed_steps"] == 0 else "partial"
        return build_report(goal, status, company, plan["steps"], ex.records, metrics, brief, grounding, ex.evidence,
                            dict(ex.stats), plan.get("assumptions", []), time.monotonic() - t0)

    def _derive_metrics(self, company: str) -> list[dict]:
        ex, tr = self.executor, self.trace
        pages = [{**e, "text": e["text"][: self.cfg.evidence_char_limit]} for e in ex.evidence if e["kind"] == "page"]
        if not pages:
            tr.log("ANALYSE", "no fetched pages -> nothing to compute")
            return []
        try:
            calcs = self.llm.call("derive", {"company": company, "evidence": pages, "max_items": 6}).get("calculations", [])
        except Exception as e:
            tr.log("ANALYSE", f"could not derive calculations ({e}); continuing without metrics")
            return []
        out = []
        for i, c in enumerate(calcs, 1):
            rec = ex.run_step({"id": f"c{i}", "tool": "calculator", "args": {"expression": c.get("expression", "")},
                               "purpose": c.get("label", "")}, phase="analysis")
            if rec["status"] == "ok":
                out.append({"label": c["label"], "expression": rec["args"]["expression"], "value": ex.results[rec["id"]]["value"],
                            "source_ids": c.get("source_ids", [])})
        return out
