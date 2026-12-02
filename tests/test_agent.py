import pytest

from agent.config import Config
from agent.core import Agent
from agent.executor import Executor
from agent.fixtures import SimulatedFetch, SimulatedSearch
from agent.llm import MockLLM, extract_company, extract_json
from agent.planner import validate_plan
from agent.reporter import verify_findings
from agent.tools import Calculator, FaultyToolBox, ToolBox
from agent.trace import Trace

GOAL = "Produce a competitive-landscape brief for NimbusNote"
FAST = Config(backoff=0.0)


def toolbox(faults="none"):
    tb = ToolBox([SimulatedSearch(), SimulatedFetch(), Calculator()])
    return tb if faults == "none" else FaultyToolBox(tb, faults)


def run(goal=GOAL, faults="none", cfg=FAST, llm=None):
    return Agent(llm or MockLLM(), toolbox(faults), cfg, Trace(echo=False), sleep=lambda s: None).run(goal)


# ---- planning ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("goal,expected", [
    ("Competitive brief for Stripe", "Stripe"), ("brief on the company Acme Robotics please", "Acme Robotics"),
    ("Make me a brief", None)])
def test_extract_company(goal, expected):
    assert extract_company(goal) == expected


def test_extract_json_handles_fences_and_prose():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! {"a": 2} hope that helps') == {"a": 2}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_validate_plan_catches_problems():
    names = {"web_search", "fetch_page"}
    good = [{"id": "s1", "tool": "web_search", "args": {"query": "x"}}, {"id": "s2", "tool": "fetch_page", "args": {"url": "@s1.url.0"}}]
    assert validate_plan(good, names, 8) == []
    bad = [{"id": "s1", "tool": "fetch_page", "args": {"url": "@s2.url.0"}}, {"id": "s1", "tool": "teleport", "args": {}}, {"id": "s3"}]
    errs = " | ".join(validate_plan(bad, names, 8))
    assert "not an earlier step" in errs and "duplicate step id" in errs and "unknown tool" in errs and "malformed step" in errs
    assert validate_plan([], names, 8) and validate_plan(good * 5, names, 3)


class BadPlanLLM(MockLLM):
    """Returns an invalid plan first, then a valid one: the agent must ask once more."""
    def __init__(self):
        self.plan_calls = 0

    def _plan(self, p):
        self.plan_calls += 1
        if self.plan_calls == 1:
            return {"company": "NimbusNote", "steps": [{"id": "s1", "tool": "teleport", "args": {}}], "rationale": "", "assumptions": []}
        assert p.get("feedback")
        return super()._plan(p)


def test_invalid_plan_triggers_one_repair_round():
    llm = BadPlanLLM()
    assert run(llm=llm)["status"] == "success" and llm.plan_calls == 2


class AlwaysBadPlanLLM(MockLLM):
    def _plan(self, p):
        return {"company": "X", "steps": [{"id": "s1", "tool": "teleport", "args": {}}], "rationale": "", "assumptions": []}


def test_twice_invalid_plan_yields_structured_failure_not_crash():
    rep = run(llm=AlwaysBadPlanLLM())
    assert rep["status"] == "failed" and "invalid plan" in rep["error"]


# ---- end-to-end ----------------------------------------------------------------------------------------
def test_clean_run_is_successful_and_fully_grounded():
    rep = run()
    assert rep["status"] == "success" and rep["grounding_score"] == 1.0
    assert {c["name"] for c in rep["competitors"]} == {"PaperTrail", "Quillbase", "MindMesh"}
    assert {s["tool"] for s in rep["execution"]} == {"web_search", "fetch_page", "calculator"}
    assert any(abs(m["value"] - 38 / 4.2) < 1e-9 for m in rep["metrics"])


def test_ambiguous_goal_stops_and_asks():
    rep = run("Make me a brief")
    assert rep["status"] == "needs_clarification" and rep["clarification_question"] and not rep["execution"]


@pytest.mark.parametrize("fault", ["timeout", "empty_page", "bad_response", "timeout,empty_page,bad_response"])
def test_injected_faults_are_recovered(fault):
    rep = run(faults=fault)
    assert rep["status"] == "success"
    assert rep["stats"].get("recovered_steps", 0) >= 1
    assert rep["grounding_score"] == 1.0


def test_permanent_fetch_failure_degrades_gracefully():
    rep = run(faults="permanent")
    assert rep["status"] == "partial"
    assert any("circuit breaker" in s["note"] for s in rep["execution"])
    assert any("snippets only" in c for c in rep["caveats"])
    assert rep["findings"]  # still produced something useful from snippets


# ---- executor details ------------------------------------------------------------------------------------------
def make_executor(faults="none", cfg=FAST):
    return Executor(toolbox(faults), MockLLM(), cfg, Trace(echo=False), sleep=lambda s: None)


def test_backoff_is_exponential():
    delays = []
    ex = Executor(toolbox("permanent"), MockLLM(), Config(backoff=0.5, max_retries=2), Trace(echo=False), sleep=delays.append)
    ex.run_step({"id": "s1", "tool": "web_search", "args": {"query": "NimbusNote overview"}})
    ex.run_step({"id": "s2", "tool": "fetch_page", "args": {"url": "https://nimbusnote.example/about"}})
    assert delays == [0.5, 1.0]


def test_dependent_step_is_skipped_when_its_dependency_failed():
    ex = make_executor()
    ex.run_step({"id": "s1", "tool": "web_search", "args": {"query": "zzzz qqqq"}})   # no hits -> empty -> fix -> still empty -> fail
    rec = ex.run_step({"id": "s2", "tool": "fetch_page", "args": {"url": "@s1.url.0"}})
    assert ex.records[0]["status"] == "failed" and rec["status"] == "skipped" and rec["skip_kind"] == "dependency"


def test_never_refetches_the_same_url():
    ex = make_executor()
    ex.run_step({"id": "s1", "tool": "web_search", "args": {"query": "NimbusNote competitors alternatives"}})
    urls = []
    for i in range(3):
        r = ex.run_step({"id": f"f{i}", "tool": "fetch_page", "args": {"url": "@s1.url.0"}})
        urls.append(r["args"]["url"])
    assert len(set(urls)) == 3


def test_circuit_breaker_opens_after_threshold():
    ex = make_executor("permanent")
    ex.run_step({"id": "s1", "tool": "web_search", "args": {"query": "NimbusNote overview"}})
    for i, u in enumerate(["nimbusnote.example/about", "quillbase.example/about", "mindmesh.example/press"]):
        ex.run_step({"id": f"f{i}", "tool": "fetch_page", "args": {"url": f"https://{u}"}})
    assert [r["status"] for r in ex.records[1:]] == ["failed", "failed", "skipped"]
    assert ex.circuit_open("fetch_page")


def test_replan_runs_when_too_few_pages(monkeypatch):
    class OnePagePlan(MockLLM):
        def _plan(self, p):
            plan = super()._plan(p)
            plan["steps"] = plan["steps"][:3]       # s1, s2, s3 -> only ONE page fetched
            return plan
    rep = run(llm=OnePagePlan())
    assert any(s["phase"] == "replan" for s in rep["execution"])


class BrokenFixLLM(MockLLM):
    def _fix(self, p):
        raise RuntimeError("model down")


def test_broken_recovery_model_does_not_crash_the_run():
    rep = run(faults="empty_page", llm=BrokenFixLLM())
    assert rep["status"] == "partial"
    assert any("recovery model unavailable" in s["note"] for s in rep["execution"])


# ---- self-verification ---------------------------------------------------------------------------------------------
def test_verify_findings_flags_hallucinated_numbers_and_sources():
    ev = [{"id": "e1", "text": "Acme has 4.2 million users and was founded in 2019."}]
    f = [{"claim": "Acme has 4.2 million users.", "source_id": "e1"},
         {"claim": "Acme has 9.9 million users.", "source_id": "e1"},
         {"claim": "Acme exists.", "source_id": "e42"}]
    v = verify_findings(f, ev)
    assert len(v["grounded"]) == 1 and len(v["ungrounded"]) == 2 and v["score"] == 0.33


class HallucinatingLLM(MockLLM):
    def _synthesize(self, p):
        out = super()._synthesize(p)
        out["findings"].append({"claim": "NimbusNote reports 99 million registered users.", "source_id": "e6"})
        return out


def test_agent_drops_hallucinated_findings_and_says_so():
    rep = run(llm=HallucinatingLLM())
    assert all("99 million" not in f["claim"] for f in rep["findings"])
    assert len(rep["unverified_findings"]) == 1 and any("failed source verification" in c for c in rep["caveats"])


def test_outputs_survive_non_cp1252_characters(tmp_path):
    """Regression: 'SΛMSUNG' crashed saving on Windows (cp1252 default). Files must be written as UTF-8."""
    import json, subprocess, sys
    from agent.trace import Trace
    t = Trace(echo=False)
    t.log("TEST", "SΛMSUNG 삼성전자")
    t.save(tmp_path)
    assert "SΛMSUNG" in (tmp_path / "transcript.txt").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "trace.jsonl").read_text(encoding="utf-8").splitlines()[0])["msg"] == "SΛMSUNG 삼성전자"
