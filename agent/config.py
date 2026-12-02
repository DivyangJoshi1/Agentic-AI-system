from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Config:
    max_steps: int = 8              # hard cap on planned tool steps
    max_retries: int = 2            # retries per step (transient retry or LLM-guided fix)
    backoff: float = 0.5            # base seconds for exponential backoff
    tool_timeout: float = 10.0      # per HTTP request
    max_replans: int = 1            # how many times we may ask the planner for extra steps
    circuit_threshold: int = 2      # terminal failures of one tool before we stop calling it
    min_pages: int = 2              # fewer fetched pages than this triggers a replan
    page_char_limit: int = 6000     # chars of page text kept per fetch
    evidence_char_limit: int = 2500 # chars of each evidence item shown to the LLM
