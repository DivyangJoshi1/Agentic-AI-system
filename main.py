#!/usr/bin/env python3
"""CLI entry point.

Examples
  python main.py "Produce a competitive-landscape brief for Stripe"              # live web + Gemini/Anthropic model
  python main.py --offline "Produce a competitive-landscape brief for NimbusNote"  # simulated tools + mock LLM
  python main.py --offline --inject-failure timeout,empty_page,bad_response "...NimbusNote"
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

from agent.config import Config
from agent.core import Agent
from agent.fixtures import SimulatedFetch, SimulatedSearch
from agent.llm import LLMError, build_llm
from agent.reporter import render_markdown
from agent.tools import Calculator, FaultyToolBox, FetchPage, ToolBox, WebSearch
from agent.trace import Trace


def build_toolbox(kind: str, cfg: Config) -> ToolBox:
    if kind == "simulated":
        return ToolBox([SimulatedSearch(), SimulatedFetch(), Calculator()])
    return ToolBox([WebSearch(cfg.tool_timeout), FetchPage(cfg.tool_timeout, cfg.page_char_limit), Calculator()])


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252; never crash on a non-Latin character
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    for stream in (sys.stdout, sys.stderr):  # Windows consoles can be cp1252: never crash on exotic characters
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Agentic competitive-landscape researcher")
    ap.add_argument("goal", help="natural-language goal, e.g. 'Competitive brief for Stripe'")
    ap.add_argument("--offline", action="store_true", help="shorthand for --llm mock --tools simulated (no network, no API key)")
    ap.add_argument("--llm", choices=["auto", "gemini", "anthropic", "mock"], default="auto")
    ap.add_argument("--tools", choices=["live", "simulated"], default="live")
    ap.add_argument("--inject-failure", default="none", metavar="MODES",
                    help="comma-separated: timeout,empty_page,bad_response,permanent (default none)")
    ap.add_argument("--max-retries", type=int, default=2)
    ap.add_argument("--backoff", type=float, default=0.5)
    ap.add_argument("--out-dir", default=None, help="where to write report.json/report.md/transcript.txt/trace.jsonl")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr): 
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if args.offline:
        args.llm, args.tools = "mock", "simulated"
    if args.llm == "auto" and not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or os.getenv("ANTHROPIC_API_KEY")):
        # Refuse instead of silently falling back to the mock model: a run that LOOKS live but used MockLLM is misleading.
        print("error: no GEMINI_API_KEY / ANTHROPIC_API_KEY found in this shell.\n"
              "  Set a key (PowerShell: $env:GEMINI_API_KEY = \"...\"), or pass --offline to use the mock model on purpose.",
              file=sys.stderr)
        return 2

    cfg = Config(max_retries=args.max_retries, backoff=args.backoff)
    try:
        llm = build_llm(args.llm)
        toolbox = build_toolbox(args.tools, cfg)
        if args.inject_failure != "none":
            toolbox = FaultyToolBox(toolbox, args.inject_failure)
    except (LLMError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    trace = Trace()
    trace.raw(f"# run config: llm={getattr(llm, 'model', 'mock')} ({type(llm).__name__}) tools={args.tools} inject_failure={args.inject_failure} max_retries={cfg.max_retries}")
    report = Agent(llm, toolbox, cfg, trace).run(args.goal)

    md = render_markdown(report)
    trace.section("FINAL REPORT (Markdown; JSON saved alongside)")
    trace.raw(md)
    out = Path(args.out_dir or Path("runs") / datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    trace.save(out)
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    (out / "report.md").write_text(md, encoding="utf-8")
    print(f"\nArtifacts written to {out}/", file=sys.stderr)
    return 0 if report["status"] in ("success", "partial", "needs_clarification") else 1


if __name__ == "__main__":
    raise SystemExit(main())
