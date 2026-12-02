from __future__ import annotations

import re

REF = re.compile(r"^@(\w+)\.url(?:\.(\d+))?$")


def validate_plan(steps: list, tool_names: set[str], max_steps: int, known_ids: set[str] | None = None) -> list[str]:
    """Return a list of problems (empty = valid). Catches malformed LLM plans before anything executes."""
    errors: list[str] = []
    if not isinstance(steps, list) or not steps:
        return ["plan has no steps"]
    if len(steps) > max_steps:
        errors.append(f"plan has {len(steps)} steps; max is {max_steps}")
    seen = set(known_ids or ())
    for s in steps:
        if not isinstance(s, dict) or not {"id", "tool", "args"} <= set(s):
            errors.append(f"malformed step: {s!r}")
            continue
        if s["id"] in seen:
            errors.append(f"duplicate step id {s['id']}")
        if s["tool"] not in tool_names:
            errors.append(f"step {s['id']} uses unknown tool {s['tool']!r}")
        if not isinstance(s["args"], dict):
            errors.append(f"step {s['id']} args must be an object")
        else:
            for v in s["args"].values():
                if isinstance(v, str) and v.startswith("@"):
                    m = REF.match(v)
                    if not m:
                        errors.append(f"step {s['id']} has bad reference {v!r}")
                    elif m.group(1) not in seen:
                        errors.append(f"step {s['id']} references {m.group(1)!r} which is not an earlier step")
        seen.add(s["id"])
    return errors
