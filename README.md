# Competitive-Landscape Agent

An autonomous agent that takes a high-level goal such as *"Produce a competitive-landscape brief for Stripe"*,
plans the work, researches the public web with tools, recovers from failures, and returns a structured report
(JSON and Markdown) in which every claim is checked against the source it cites.

Built for the *Agentic AI Engineer Intern* take-home assignment. Pure Python, no agent framework.

**Task domain:** Appendix A, prompt 4: *"Given a company name, produce a short competitive-landscape brief using public web data."* The sample runs cover three different companies: Stripe (US fintech), Samsung (Korean electronics and semiconductors) and Jio (Indian telecom).

**Contents:** [Features](#features) · [Architecture](#architecture) · [Installation](#installation) ·
[Configuration](#configuration) · [Usage](#usage) · [Output](#output) · [Sample runs](#sample-runs) ·
[Testing](#testing) · [Assumptions, mock data and simulated tools](#assumptions-mock-data-and-simulated-tools) ·
[Limitations](#limitations) · [Troubleshooting](#troubleshooting) ·
[Assignment checklist](#assignment-checklist) · [Project structure](#project-structure) · [Security](#security)

## Features

- **Visible planning:** the LLM produces a JSON plan (rationale, assumptions, steps) that is validated and printed before anything runs.
- **Three tools:** `web_search`, `fetch_page` and `calculator`, each validating its arguments and its results.
- **Self-correction:** backoff retries, LLM-guided fixes (other URL, reworded query), a per-tool circuit breaker, one replan, and graceful degradation to a partial report.
- **Ambiguity handling:** if the goal names no company, the agent stops and asks instead of guessing.
- **Self-evaluation:** every finding must cite an evidence item; a verifier drops findings whose source is missing or whose numbers are not in the source text.
- **Failure injection:** `--inject-failure` breaks tools on purpose so recovery can be demonstrated on demand.
- **Observability:** a human-readable transcript plus machine-readable JSONL events for every run.
- **Swappable backends:** Gemini, Anthropic or a deterministic mock model; live or simulated tools.

## Architecture

![Architecture diagram](docs/architecture.png)

Editable source: [`docs/architecture.svg`](docs/architecture.svg).

| Stage | What happens | Code |
|---|---|---|
| 1. Plan | The LLM turns the goal into a JSON plan. A validator rejects unknown tools, duplicate ids, forward references and over-long plans, with one repair round. No company named: the agent stops with `needs_clarification`. | `core.py`, `planner.py` |
| 2. Execute | Steps run in order. References such as `@s2.url.1` resolve to real URLs; a URL is never fetched twice. | `executor.py` |
| 3. Recover | Transient error: exponential backoff retry. Empty, malformed or 404 result: the LLM proposes a fix for the same tool. Retries exhausted: the step fails and the run continues. Two failed steps of one tool: the circuit breaker stops calling it. Fewer than two pages read: one replan. | `executor.py`, `core.py` |
| 4. Analyse | The LLM proposes calculations from the evidence; they run through the calculator tool on the same recovery path. | `core.py` |
| 5. Synthesise and verify | The LLM writes findings as `{claim, source_id}`; the verifier removes any that are not grounded. | `reporter.py` |
| 6. Report | `report.json`, `report.md`, `transcript.txt`, `trace.jsonl`. | `reporter.py`, `main.py` |

**Tools** (`agent/tools.py`)

| Tool | Behaviour |
|---|---|
| `web_search` | DuckDuckGo HTML; if it yields nothing parseable (for example a bot-check page) it falls back to the Wikipedia search API, retrying with shorter queries. The result records which engine answered and why a fallback happened. |
| `fetch_page` | Downloads a page and extracts readable text. SSRF guard: public http/https hosts only. |
| `calculator` | Arithmetic via an AST whitelist; no `eval`. |

## Installation

Requires Python 3.10 or newer (tested on 3.12 and 3.13).

**Windows PowerShell**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
pip install -r requirements.txt
```

**macOS / Linux**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

API keys are read from environment variables only.

| Variable | Purpose | Default |
|---|---|---|
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | Gemini access | none |
| `GEMINI_MODEL` | Gemini model name | `gemini-3.5-flash` |
| `ANTHROPIC_API_KEY` | Anthropic access (optional backend) | none |
| `AGENT_MODEL` | Anthropic model name | `claude-sonnet-5-5` |

Model names change over time. If you get HTTP 404, run `python scripts/list_models.py` and set `GEMINI_MODEL`.

| CLI flag | Meaning |
|---|---|
| `--llm {auto,gemini,anthropic,mock}` | Model backend. `auto` picks Gemini, then Anthropic, and **refuses to run if no key is set** (it never silently uses the mock). |
| `--tools {live,simulated}` | Real web tools or synthetic fixtures. |
| `--offline` | Shorthand for `--llm mock --tools simulated`. |
| `--inject-failure MODES` | Comma-separated: `timeout`, `empty_page`, `bad_response`, `permanent`. |
| `--max-retries N`, `--backoff S` | Retry budget per step (default 2) and base backoff seconds (default 0.5). |
| `--out-dir DIR` | Output folder (default `runs/<timestamp>/`). |

Other limits (step cap, circuit threshold, page size, ...) live in `agent/config.py`.

## Usage

**PowerShell**
```powershell
$env:GEMINI_API_KEY = "your-key"
python scripts\preflight.py       # checks Python, key, live search, live fetch and a real model call
python main.py "Produce a competitive-landscape brief for Stripe"
```

**bash**
```bash
export GEMINI_API_KEY=your-key
python scripts/preflight.py
python main.py "Produce a competitive-landscape brief for Stripe"
```

Free-tier Gemini keys are rate limited. The client retries 429/5xx with backoff, so a run can take from seconds to a few minutes.

**Induce failures on purpose** (modes can be combined):

| Mode | What breaks | Expected recovery |
|---|---|---|
| `timeout` | the first `fetch_page` times out | backoff and retry |
| `empty_page` | the 2nd distinct URL returns an empty page | the LLM picks another URL |
| `bad_response` | the first `web_search` returns garbled JSON | the LLM rewords the query |
| `permanent` | every `fetch_page` fails | retries, circuit breaker, partial report from snippets |

```powershell
python main.py --inject-failure timeout,empty_page,bad_response "Produce a competitive-landscape brief for Samsung"
python main.py --inject-failure permanent "Produce a competitive-landscape brief for Jio"
python main.py "Make me a brief"      # ambiguous goal: the agent asks which company and stops
```

**Exit codes:** `0` success, partial or needs_clarification; `1` the run failed; `2` configuration error (for example no API key).

## Output

Each run writes four files to `runs/<timestamp>/` (or `--out-dir`):

| File | Content |
|---|---|
| `transcript.txt` | Planning trace, tool calls, errors, recoveries and the final report. First line records model, tools and injected faults. |
| `report.md` | The final brief in Markdown. |
| `report.json` | The same report as JSON. |
| `trace.jsonl` | Timestamped machine-readable events. |

`report.json` keys: `goal`, `status` (`success` | `partial` | `needs_clarification` | `failed`), `company`, `assumptions`,
`summary`, `target`, `competitors[{name, positioning, source_ids}]`, `metrics[{label, expression, value, source_ids}]`,
`findings[{claim, source_id}]`, `unverified_findings`, `caveats`, `grounding_score`, `plan`, `execution` (per step: tool,
status, retries, recovered, error attempts), `sources[{id, kind, url, title}]`, `stats`, `error`.

## Sample runs

All seven runs in [`runs/`](runs/) are **live**: real web requests and a real Gemini model (`gemini-3.5-flash` or
`gemini-3.5-flash-lite`, as recorded on each transcript's first line). Model output is not deterministic, so a rerun will differ.

**Featured runs** (read these first):

| Run | Goal | Faults injected | Status | Grounding | Recovered steps | Time | What to look for |
|---|---|---|---|---|---|---|---|
| [`live_clean`](runs/live_clean/transcript.txt) | Stripe | none | success | 1.0 | 1 | 15 s | A normal run: plan, 2 searches, 2 page fetches, calculator. One genuinely empty search is recovered by an LLM-reworded query. Competitors: Adyen, Block, PayPal. |
| [`live2_faults`](runs/live2_faults/transcript.txt) | Samsung | timeout, empty_page, bad_response | success | 1.0 | 3 | 119 s | All three injected faults recovered: 1 backoff retry and 2 LLM-guided fixes. Richest brief: Apple, SK Hynix, LG, Xiaomi, Micron. |
| [`live_degraded`](runs/live_degraded/transcript.txt) | Jio | permanent, empty_page, bad_response | partial | 1.0 | 2 | 388 s | Page fetches fail permanently, so the circuit breaker opens and the report is built from search snippets with explicit caveats. Several searches also came back empty organically. |

**Additional runs:**

| Run | Goal | Faults injected | Status | Grounding | Time | Notes |
|---|---|---|---|---|---|---|
| [`live_faults`](runs/live_faults/transcript.txt) | Stripe | timeout, empty_page, bad_response | success | 1.0 | 24 s | 4 steps recovered, but the brief is thin (one competitor identified). |
| [`live2_clean`](runs/live2_clean/transcript.txt) | Samsung | none | success | 1.0 | 82 s | Searches returned the same page repeatedly, so the agent replanned once. The replan added only searches. Derived metrics describe Intel, not Samsung (see [Limitations](#limitations)). |
| [`live2_degraded`](runs/live2_degraded/transcript.txt) | Samsung | permanent, empty_page, bad_response | partial | 1.0 | 12 s | Snippet-only brief. The transcript shows DuckDuckGo answering with HTTP 202 (bot check) and the Wikipedia fallback taking over. |
| [`live_ambiguous`](runs/live_ambiguous/transcript.txt) | "Make me a brief" | none | needs_clarification | n/a | 1 s | The model asks which company is meant; no tool is called. |

Every folder also contains `report.md`, `report.json` and `trace.jsonl`.

## Testing

```powershell
python -m pytest -q      # 60 tests; no network and no API key required
```

The suite covers tool validation and error mapping, the SSRF guard, the safe calculator, search parsing and fallback,
plan validation, retry/backoff, LLM-guided recovery, the circuit breaker, replanning, deduplication, failure injection,
the grounding verifier (including hallucinated numbers), the Gemini client (mocked HTTP), UTF-8 output on Windows,
and CLI behaviour. It runs on the mock model and simulated tools described below.

## Assumptions, mock data and simulated tools

The assignment provides no dataset, so everything the agent knows comes from tools at run time. What is simulated, and why:

- **Offline mode (`--offline`)** uses a deterministic rule-based `MockLLM` and simulated tools that serve **synthetic
  fixtures about fictional companies** (NimbusNote, PaperTrail, Quillbase, MindMesh; see `agent/fixtures.py`).
  No fixture describes a real company and every number is invented. Purpose: make the tests reproducible and let a
  reviewer try the agent without credentials. The simulated tools reuse the live tools' result validation, so the agent
  code path is identical. The mock model is not intelligent; it only understands the fixture-style sentences.
- **None of the sample runs use the mock model or fixtures.** `check_submission.py` verifies this from each transcript's first line.
- **Failure injection** wraps real tools to fail on demand; it is how the "deliberately induced failure" requirement is demonstrated.
- **Assumptions:** the goal names one unambiguous company; public web pages are the only source; the plan's own
  assumptions are listed in each report.

## Limitations

- **Evidence quality.** In every sample run all sources came from en.wikipedia.org: DuckDuckGo answered the search tool with a bot-check page (HTTP 202, visible in the `live2_degraded` transcript), so the Wikipedia fallback served the queries. Briefs are only as good as Wikipedia snippets and pages.
- **Grounding is not relevance.** The verifier proves a claim matches its cited source, not that the source concerns the target company. In `live2_clean` all six derived metrics are about Intel inside a Samsung brief.
- **Weak analysis phase.** Metrics are computed from snippets without checking comparability; `live2_faults` labels ratios "(USD)" and includes an unrelated Android-versus-Windows share.
- **Replan can be shallow.** In `live2_clean` the replan added two searches but no page fetches.
- **Latency.** Free-tier rate limits and retries produced runs from 1 s to 388 s. There is no token or cost budget.
- The Anthropic backend is implemented but was not run live and has no tests; every live run used Gemini.
- Samples are small: three companies and seven runs.

See [`WRITEUP.md`](WRITEUP.md) for design decisions and what would be done with more time.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `error: no GEMINI_API_KEY / ANTHROPIC_API_KEY found` | Set a key in this shell (`$env:GEMINI_API_KEY = "..."`), or use `--offline` on purpose. Environment variables last only for the current window. |
| Gemini HTTP 404 (model not found) | Run `python scripts/list_models.py` and set `GEMINI_MODEL`. |
| Gemini HTTP 429 or "no quota" | Free-tier rate limit: wait a minute and retry, or pick another model. The error text includes Google's message. |
| `running scripts is disabled` when activating the venv | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned`, then activate again. |
| Search results all come from Wikipedia | DuckDuckGo is returning a bot-check page. Run `python scripts/debug_search.py "your query"` to see what each backend returns. |
| `UnicodeEncodeError` on Windows | Fixed (all files are written as UTF-8). Update to the latest `main.py` and `agent/trace.py`. |

Helper scripts: `scripts/preflight.py` (check every live dependency), `scripts/list_models.py` (list usable Gemini models),
`scripts/debug_search.py` (inspect search backends), `scripts/check_submission.py` (verify deliverables, classify runs as live or not, scan for leaked keys).

## Assignment checklist

| Requirement | Where it is met |
|---|---|
| (a) Accept a high-level goal | CLI argument in `main.py` |
| (b) Autonomously decompose into steps | Planner and validator: `core.py`, `planner.py` |
| (c) At least two distinct tools | `web_search`, `fetch_page`, `calculator`: `tools.py` |
| (d) Self-correct on failure | Retry/backoff, LLM-guided fixes, circuit breaker, replan: `executor.py` |
| (e) Final structured report | `report.json` and `report.md`: `reporter.py` |
| No provided dataset; document mock data | [Assumptions, mock data and simulated tools](#assumptions-mock-data-and-simulated-tools) |
| Visible planning trace | `[PLAN]` lines at the top of every `transcript.txt` |
| At least one deliberately induced failure | `--inject-failure`; see `live2_faults` and `live_degraded` |
| Source code and README with setup and run steps | This repository and README |
| Architecture diagram | `docs/architecture.png` and `.svg` |
| 2-3 sample run transcripts | Featured runs: `live_clean`, `live2_faults`, `live_degraded` (four more in `runs/`) |
| One-page write-up | [`WRITEUP.md`](WRITEUP.md) |
| Beyond the minimum | Grounding verifier, circuit breaker, failure injection, preflight and diagnostic scripts, 60 tests, JSONL tracing |

## Project structure

```
main.py                  CLI entry point
agent/core.py            Agent loop: plan, execute, replan, analyse, synthesise, verify
agent/planner.py         Plan validation and reference syntax
agent/executor.py        Step execution, retries, recovery, circuit breaker, evidence store
agent/tools.py           web_search, fetch_page, calculator, ToolBox, FaultyToolBox
agent/llm.py             GeminiLLM, AnthropicLLM, prompts, MockLLM, build_llm
agent/fixtures.py        Synthetic offline data and simulated tools
agent/reporter.py        Grounding verifier, report assembly, Markdown rendering
agent/trace.py           Transcript and JSONL events
agent/config.py          Tunable limits
scripts/                 preflight, list_models, debug_search, check_submission
tests/                   Unit and end-to-end tests
docs/                    Architecture diagram
runs/                    Live sample runs
WRITEUP.md               One-page write-up
```

## Security

API keys come from environment variables and are never written to disk or to run outputs (`check_submission.py` scans for them).
`fetch_page` accepts only http(s) URLs and refuses hosts that resolve to private, loopback or link-local addresses.
The calculator parses expressions with an AST whitelist and never calls `eval`.
