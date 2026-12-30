"""Shared robust JSON-extraction helper."""

import json
import logging
import re

logger = logging.getLogger(__name__)


def extract_json(text: str) -> dict:
    """Best-effort extraction of a JSON object from arbitrary LLM text output."""
    if not text or not isinstance(text, str):
        return {}

    candidates: list[str] = []

    # 1. Markdown code fence ```json ... ``` or ``` ... ```
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence_match:
        candidates.append(fence_match.group(1).strip())

    # 2. Raw text as-is
    candidates.append(text.strip())

    # 3. First {...} block via brace matching (handles stray prose around JSON)
    brace_start = text.find("{")
    if brace_start != -1:
        depth = 0
        for i in range(brace_start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    candidates.append(text[brace_start:i + 1])
                    break

    for candidate in candidates:
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except (json.JSONDecodeError, ValueError):
            continue

    logger.warning("extract_json: could not parse any JSON from text (%d chars)", len(text))
    return {}
