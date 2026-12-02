"""LLM backends. The agent talks to the model through ONE method: call(task, payload) -> dict.

Tasks: plan | fix | replan | derive | synthesize.
  * GeminiLLM / AnthropicLLM - real models, prompts below, JSON-only replies (parsed defensively, one re-ask on bad JSON).
  * MockLLM       - deterministic, rule-based stand-in so the whole pipeline (and the tests) run offline.
"""
from __future__ import annotations

import datetime
import json
import os
import re


class LLMError(RuntimeError):
    pass


def extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        if a != -1 and b > a:
            try:
                return json.loads(text[a : b + 1])
            except json.JSONDecodeError:
                pass
    raise ValueError("no valid JSON object found")


# --------------------------------------------------------------------------- prompts (real LLM)
_SYS = "You are one module of an autonomous research agent. Reply with a single JSON object and nothing else."

REF_HELP = ('Steps may reference URLs from an earlier web_search step with the string "@<step_id>.url.<n>" '
            '(n = 0-based result index, default 0), e.g. {"url": "@s1.url.0"}. Never invent URLs.')


def _p_plan(p):
    return _SYS, f"""Today is {p['today']}. Goal from the user:
{p['goal']!r}

Available tools: {json.dumps(p['tools'])}
{REF_HELP}
{('Your previous plan was rejected: ' + '; '.join(p['feedback'])) if p.get('feedback') else ''}

Produce a plan for a competitive-landscape brief on the company named in the goal.
Rules: at most {p['max_steps']} steps; use at least web_search and fetch_page; search first, then fetch pages from the
results; the calculator is used later in an analysis phase, so do NOT plan calculator steps now.
SEARCH QUERIES MUST BE SHORT: 2-5 keywords, centred on a company name (e.g. "Samsung Electronics", "Samsung competitors",
"SK Hynix Micron"). The search backend is keyword-based, so long natural-language queries return nothing.
If the goal does not clearly name a company, set "company" to null and put a short question in "clarification_needed".
JSON schema:
{{"company": str|null, "clarification_needed": str|null, "rationale": str (2-3 sentences),
  "assumptions": [str], "steps": [{{"id": "s1", "tool": str, "args": {{...}}, "purpose": str}}]}}"""


def _p_fix(p):
    return _SYS, f"""A tool call failed. Decide how to recover.
Step: {json.dumps(p['step'])}
Args used: {json.dumps(p['args'])}
Error: {json.dumps(p['error'])}
Untried candidate URLs (for fetch_page): {json.dumps(p.get('alternatives', []))}
Retries used so far: {p['attempt']}
Options: {{"action": "retry", "args": {{...changed args only...}}, "reason": str}} or {{"action": "skip", "reason": str}}.
Keep the same tool. For fetch_page choose one of the untried URLs. For web_search reformulate the query.
For calculator fix the expression. Skip if recovery is unlikely."""


def _p_replan(p):
    return _SYS, f"""Goal: {p['goal']!r}. Company: {p['company']}.
Evidence is insufficient: {p['reason']}.
Completed steps: {json.dumps(p['completed'])}
Failed steps: {json.dumps(p['failed'])}
Existing step ids: {p['existing_ids']}. {REF_HELP}
Propose at most {p['max_new']} NEW steps (new unique ids, e.g. r1, r2) that try a different angle. The plan MUST be one
short keyword web_search (2-4 words) followed by a fetch_page of its first result, e.g. r1 = web_search, r2 = fetch_page
with url "@r1.url.0". Searches alone gather no new pages. Do not repeat earlier queries.
JSON: {{"rationale": str, "steps": [{{"id": str, "tool": str, "args": {{...}}, "purpose": str}}]}}"""


def _p_derive(p):
    return _SYS, f"""Company: {p['company']}. Below is evidence gathered from the web (ids e1, e2, ...).
Propose up to {p['max_items']} numeric comparisons worth computing, using ONLY numbers that literally appear in the evidence.
Only compute things about {p['company']} itself or comparing {p['company']} with a named competitor. If the evidence contains
no figures about {p['company']} (or the page is about a different company), return an empty list: irrelevant maths is worse than none.
Each must be a plain arithmetic expression for the calculator tool (numbers and + - * / only; convert 'million' to 1000000).
Evidence: {json.dumps(p['evidence'])}
JSON: {{"calculations": [{{"label": str, "expression": str, "source_ids": [str]}}]}}"""


def _p_synth(p):
    return _SYS, f"""Goal: {p['goal']!r}. Target company: {p['company']}.
Evidence: {json.dumps(p['evidence'])}
Computed metrics: {json.dumps(p['metrics'])}
Failed/skipped steps (mention limitations honestly): {json.dumps(p['failures'])}

Write the competitive brief. EVERY finding must be a single factual claim that is literally supported by exactly one
evidence item, cited by its id; any number in a claim must appear verbatim in that item. Do not use outside knowledge.
RELEVANCE: ignore evidence items that are not about {p['company']}, its products, or its direct competitors. Never pad the brief
with facts about unrelated companies (a true but irrelevant fact is a failure). "competitors" must be companies the evidence
explicitly describes as competing with {p['company']} or operating in the same segments. If there is too little relevant
evidence, say so in "caveats" and keep the brief short.
JSON: {{"summary": str (3-4 sentences), "target": {{"name": str, "profile": str}},
 "competitors": [{{"name": str, "positioning": str, "source_ids": [str]}}],
 "findings": [{{"claim": str, "source_id": str}}], "caveats": [str]}}"""


PROMPTS = {"plan": _p_plan, "fix": _p_fix, "replan": _p_replan, "derive": _p_derive, "synthesize": _p_synth}


def _call_json(task: str, payload: dict, complete) -> dict:
    """Run a prompt through `complete(system, user) -> str` and parse JSON, re-asking once on bad JSON."""
    system, user = PROMPTS[task](payload)
    last = ""
    for _ in range(2):
        last = complete(system, user)
        try:
            return extract_json(last)
        except ValueError:
            user += "\n\nYour previous reply was not valid JSON. Reply with ONE JSON object only."
    raise LLMError(f"model returned invalid JSON for task {task!r}: {last[:200]!r}")


class AnthropicLLM:
    def __init__(self, model: str | None = None):
        try:
            import anthropic
        except ImportError as e:  # pragma: no cover
            raise LLMError("pip install anthropic to use --llm anthropic") from e
        if not os.getenv("ANTHROPIC_API_KEY"):
            raise LLMError("ANTHROPIC_API_KEY is not set")
        self.client = anthropic.Anthropic()
        self.model = model or os.getenv("AGENT_MODEL", "claude-sonnet-5-5")

    def _complete(self, system: str, user: str) -> str:
        msg = self.client.messages.create(model=self.model, max_tokens=3000, system=system,
                                          messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")

    def call(self, task: str, payload: dict) -> dict:
        return _call_json(task, payload, self._complete)


def _api_message(r) -> str:
    try:
        return str(r.json()["error"]["message"])[:400]
    except Exception:  # noqa: BLE001
        return str(getattr(r, "text", ""))[:400]


class GeminiLLM:
    """Google Gemini via the REST API (plain `requests`, no extra SDK). Free-tier keys work, but are rate
    limited, so 429/500/503 are retried with exponential backoff."""

    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, model: str | None = None, sleep=None):
        self.key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not self.key:
            raise LLMError("GEMINI_API_KEY is not set")
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
        import time
        self._sleep = sleep or time.sleep

    def _complete(self, system: str, user: str) -> str:
        import requests
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2, "maxOutputTokens": 8192},
        }
        headers = {"x-goog-api-key": self.key, "Content-Type": "application/json"}
        last = ""
        for attempt in range(5):
            try:
                r = requests.post(self.URL.format(model=self.model), headers=headers, json=body, timeout=90)
            except requests.RequestException as e:
                if attempt == 4:
                    raise LLMError(f"Gemini request failed: {e}") from e
                self._sleep(2 ** attempt)
                continue
            if r.status_code in (429, 500, 503):
                last = f"HTTP {r.status_code}: {_api_message(r)}"
                self._sleep(min(2 ** attempt * 3, 30))   # 3s, 6s, 12s, 24s ...
                continue
            if r.status_code != 200:
                raise LLMError(f"Gemini HTTP {r.status_code}: {r.text[:300]}")
            data = r.json()
            try:
                return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
            except (KeyError, IndexError, TypeError):
                reason = (data.get("promptFeedback") or {}).get("blockReason") or str(data)[:200]
                raise LLMError(f"unexpected Gemini response: {reason}")
        raise LLMError(f"Gemini kept failing after 5 attempts (rate limit, no quota for model {self.model!r}, or overload). "
                       f"Last reply -> {last}")

    def call(self, task: str, payload: dict) -> dict:
        return _call_json(task, payload, self._complete)


# --------------------------------------------------------------------------- deterministic mock
_COMPANY = re.compile(r"\b(?:for|on|of|about)\s+(?:the\s+company\s+)?[\"']?([A-Z][\w\-.]*(?:\s+[A-Z][\w\-.]*)*)")
_USERS = re.compile(r"(\d+(?:\.\d+)?) million registered users")
_ARR = re.compile(r"\$(\d+(?:\.\d+)?) million in annual recurring revenue")
_PRICE = re.compile(r"Pro costs \$(\d+) per user per month")
_FOUNDED = re.compile(r"founded in (\d{4})")
_POS = re.compile(r"Positioning: ([^.]+)\.")
_RANK = re.compile(r"Reviewers rank ([^.]+)\.")


def extract_company(goal: str) -> str | None:
    m = _COMPANY.findall(goal)
    return m[-1].strip() if m else None


def _name_from_title(title: str) -> str:
    return re.split(r"\s+-\s+", title)[0].strip()


class MockLLM:
    """Rule-based stand-in. It exercises the same control flow as a real model but is NOT intelligent:
    it only understands the fixture-style sentences used by the offline demo pages."""

    def call(self, task: str, payload: dict) -> dict:
        return getattr(self, f"_{task}")(payload)

    def _plan(self, p):
        company = extract_company(p["goal"])
        if not company:
            return {"company": None, "steps": [], "assumptions": [], "rationale": "No company name found in the goal.",
                    "clarification_needed": "Which company should the competitive brief be about?"}
        fetches = [("s3", "@s1.url.0", "Read the company's own page for first-party facts"),
                   ("s4", "@s2.url.0", "Read the top comparison article to identify competitors"),
                   ("s5", "@s2.url.1", "Read the 2nd candidate competitor page"),
                   ("s6", "@s2.url.2", "Read the 3rd candidate competitor page"),
                   ("s7", "@s2.url.3", "Read the 4th candidate competitor page")]
        steps = [
            {"id": "s1", "tool": "web_search", "args": {"query": f"{company} company overview"},
             "purpose": f"Find first-party and overview sources about {company}"},
            {"id": "s2", "tool": "web_search", "args": {"query": f"{company} competitors alternatives"},
             "purpose": "Find who the main competitors are"},
        ] + [{"id": i, "tool": "fetch_page", "args": {"url": u}, "purpose": d} for i, u, d in fetches]
        return {
            "company": company, "clarification_needed": None,
            "rationale": (f"To brief on {company} I first search for its overview and for its competitors, then read the "
                          "most relevant pages for hard facts. After gathering evidence I will compute comparable metrics "
                          "with the calculator and write a brief in which every claim cites a source."),
            "assumptions": [f"'{company}' refers to a single, unambiguous company.", "Public web pages are the only source."],
            "steps": steps[: p["max_steps"]],
        }

    def _fix(self, p):
        step, err, alts = p["step"], p["error"], p.get("alternatives", [])
        if step["tool"] == "fetch_page":
            if alts:
                return {"action": "retry", "args": {"url": alts[0]}, "reason": f"{err['kind']} on this URL; switching to the next untried candidate"}
            return {"action": "skip", "reason": "no untried candidate URLs left"}
        if step["tool"] == "web_search":
            q = p["args"].get("query", "")
            q2 = q + " official" if "official" not in q else q.rsplit(" ", 1)[0]
            return {"action": "retry", "args": {"query": q2}, "reason": f"{err['kind']}; reformulating the query"}
        return {"action": "skip", "reason": f"no known fix for {err['kind']} on {step['tool']}"}

    def _replan(self, p):
        c = p["company"]
        return {"rationale": "Too few pages could be read; trying a differently-worded search and its top hit.",
                "steps": [{"id": "r1", "tool": "web_search", "args": {"query": f"{c} pricing users revenue"}, "purpose": "Alternative search angle"},
                          {"id": "r2", "tool": "fetch_page", "args": {"url": "@r1.url.0"}, "purpose": "Read the top hit of the alternative search"}][: p["max_new"]]}

    def _derive(self, p):
        company = p["company"]
        stats = {}
        for ev in p["evidence"]:
            if ev["kind"] != "page":
                continue
            u, a = _USERS.search(ev["text"]), _ARR.search(ev["text"])
            if u and a:
                stats[_name_from_title(ev["title"])] = (float(u.group(1)), float(a.group(1)), ev["id"])
        calcs = []
        for name, (users, arr, eid) in stats.items():
            calcs.append({"label": f"ARR per registered user (USD) - {name}", "expression": f"({arr} * 1000000) / ({users} * 1000000)", "source_ids": [eid]})
        if company in stats:
            base = stats[company][1]
            for name, (_, arr, eid) in stats.items():
                if name != company:
                    calcs.append({"label": f"{name} ARR as % of {company} ARR", "expression": f"{arr} / {base} * 100", "source_ids": [eid, stats[company][2]]})
        return {"calculations": calcs[: p["max_items"]]}

    def _synthesize(self, p):
        company, ev = p["company"], sorted(p["evidence"], key=lambda e: e["kind"] != "page")  # pages first
        findings, competitors, seen = [], {}, set()
        for e in ev:
            name = _name_from_title(e["title"])
            text = e["text"]
            if name.startswith("Best "):
                m = _RANK.search(text)
                if m:
                    findings.append({"claim": f"Reviewers rank {m.group(1)}.", "source_id": e["id"]})
                continue
            if e["kind"] == "snippet" and name not in seen and "registered users" not in text:
                continue
            u, a, pr, f, pos = _USERS.search(text), _ARR.search(text), _PRICE.search(text), _FOUNDED.search(text), _POS.search(text)
            if u and (name, "users") not in seen:
                seen.add((name, "users"))
                claim = f"{name} reports {u.group(1)} million registered users" + (f" and ${a.group(1)} million in annual recurring revenue." if a else ".")
                findings.append({"claim": claim, "source_id": e["id"]})
            if pr and (name, "price") not in seen:
                seen.add((name, "price"))
                findings.append({"claim": f"{name}'s Pro plan costs ${pr.group(1)} per user per month.", "source_id": e["id"]})
            if f and (name, "founded") not in seen:
                seen.add((name, "founded"))
                findings.append({"claim": f"{name} was founded in {f.group(1)}.", "source_id": e["id"]})
            if name != company and name not in competitors and (pos or u):
                competitors[name] = {"name": name, "positioning": pos.group(1) if pos else _first_sentence(text), "source_ids": [e["id"]]}
        caveats = []
        if not any(e["kind"] == "page" for e in ev):
            caveats.append("No full pages could be retrieved; findings rely on search-result snippets only.")
        if not p["metrics"]:
            caveats.append("No numeric metrics could be derived from the evidence.")
        caveats += [f"Step {f['id']} ({f['tool']}) {f['status']}: {f['reason']}" for f in p["failures"] if f["status"] == "failed"]
        names = ", ".join(competitors) or "none identified"
        m0 = p["metrics"][0] if p["metrics"] else None
        summary = (f"Competitive brief for {company}: {len(competitors)} competitor(s) profiled ({names}). "
                   + (f"Example derived metric - {m0['label']}: {m0['value']:.2f}. " if m0 else "")
                   + "All findings below cite the evidence item they came from.")
        return {"summary": summary, "target": {"name": company, "profile": f"See findings citing {company} sources."},
                "competitors": list(competitors.values()), "findings": findings, "caveats": caveats}


def _first_sentence(t: str) -> str:
    return re.split(r"(?<=[.!?])\s", t.strip())[0]


def build_llm(name: str = "auto"):
    """auto: Gemini if GEMINI_API_KEY/GOOGLE_API_KEY, else Anthropic if ANTHROPIC_API_KEY, else mock."""
    if name == "auto":
        if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
            name = "gemini"
        elif os.getenv("ANTHROPIC_API_KEY"):
            name = "anthropic"
        else:
            name = "mock"
    return {"gemini": GeminiLLM, "anthropic": AnthropicLLM, "mock": MockLLM}[name]()
