"""Parse narrative + JSON deltas from LLM output."""
from __future__ import annotations

import json
import re


def parse_response(text: str) -> tuple[str, dict]:
    """Return (narrative, delta_dict). Delta is {} if no valid JSON found."""
    text = text.strip()

    # 1) Look for ```json ... ``` block
    match = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if match:
        json_str = match.group(1).strip()
        narrative = (text[: match.start()] + text[match.end() :]).strip()
        delta = _safe_load(json_str)
        if delta is not None:
            return narrative, delta

    # 2) Fallback: last {...} block at end of text
    match = re.search(r"\{[^{}]*\}", text)
    if match:
        json_str = match.group(0).strip()
        narrative = (text[: match.start()] + text[match.end() :]).strip()
        delta = _safe_load(json_str)
        if delta is not None:
            return narrative, delta

    # 3) No JSON found - the whole thing is narrative
    return text, {}


def _safe_load(s: str) -> dict | None:
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None