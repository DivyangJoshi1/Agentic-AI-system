# Write-up: Competitive-Landscape Agent

**Design decisions**

*A plain plan, execute, reflect loop behind one LLM interface.* The model is reached through a single method,
`call(task, payload) -> dict`, so Gemini, Anthropic and a deterministic mock are interchangeable. The model reasons
(plan, fix, replan, derive, synthesise); code owns control flow, which is why it can be unit-tested offline (60 tests).

*Validate everything the LLM or the web returns.* Plans are checked before execution; tool arguments before a call and
results after it, so an empty page or a garbled response is a failure, not data. The calculator is an AST whitelist and
`fetch_page` refuses non-public addresses.

*Layered, bounded recovery.* Transient errors get exponential backoff; other errors go to an LLM "fix" call that may
change only the arguments of the same tool. Retries are capped, a per-tool circuit breaker stops hammering a dead tool,
one replan is allowed, and a failing recovery model means "skip". Even failed runs return a structured report.

*Self-evaluation.* Findings must be `{claim, source_id}`; a verifier removes any whose source is missing or whose numbers
are absent from it. All six research runs scored 1.0.

**What the live runs showed** (7 runs, 3 companies, two Gemini models)

Injected timeouts, empty pages and garbled search responses were recovered in the Stripe and Samsung fault runs. With
page fetching permanently broken (Jio, Samsung), the circuit breaker opened and the agent delivered a `partial`
snippet-only report with explicit caveats. The ambiguous goal "Make me a brief" made the model ask which company was
meant, with no tool calls. Running live also exposed problems that offline tests had missed, now fixed with regression
tests: a Windows cp1252 crash when saving a transcript containing "SΛMSUNG"; two runs that silently used the mock model
because no API key was set (the CLI now refuses to start without a key unless `--offline` is given); and DuckDuckGo
answering with an HTTP 202 bot-check page, which led to the Wikipedia fallback with shortened retry queries and
engine reporting in the logs.

**Limitations**

- The agent is specialised for one domain: the planner prompt, the "no company named" check, the metrics step and the report format all assume a competitive brief. Other Appendix A tasks would need new prompts and tools, not just a different goal.
- Every sample run drew all its evidence from Wikipedia, so briefs are shallow and sometimes dated.
- Grounding is not relevance. In `live2_clean` all derived metrics describe Intel inside a Samsung brief, yet the grounding score is 1.0; its replan added searches but no page fetches.
- The analysis phase computes metrics from snippets without checking comparability (wrong "(USD)" labels on ratios, an unrelated Android-versus-Windows figure in `live2_faults`).
- Runs took 1 to 388 s because of free-tier rate limits and retries; there is no token or cost budget.
- The Anthropic backend was not run live. The sample is small and model output is non-deterministic.

**With more time**

1. Replace the scraped search with a real search API (or Gemini search grounding) so evidence comes from company sites, filings and news.
2. Add a relevance filter: drop evidence that never mentions the target, and require each metric's subject to be the target or a named competitor.
3. Replace lexical grounding with an entailment check (LLM-as-judge, claim versus passage) and cite passages, not pages.
4. Build a live evaluation set of about 20 companies tracking grounding, competitor coverage, latency and cost.
5. Parallelise independent fetches, add token and time budgets, and add entity disambiguation ("Apple", "Mercury").
