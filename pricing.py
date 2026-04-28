"""Anthropic model pricing as of 2026-02-01"""

PRICING = {
    "claude-opus-4-7": {"input": 15, "output": 75},
    "claude-sonnet-4-6": {"input": 3, "output": 15},
    "claude-haiku-4-5-20251001": {"input": 0.80, "output": 4},
    "claude-haiku-4-5": {"input": 0.80, "output": 4},
}


def get_pricing(model: str) -> dict:
    return PRICING.get(model, {"input": 0, "output": 0})
