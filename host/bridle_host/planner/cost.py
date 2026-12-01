"""Claude spend meter (D-44). Prices every response's usage and stops the planner once
the per-run budget is spent. Prices in USD per million tokens, from the Claude pricing
page (checked 1 Dec 2026): base input, 5-minute cache write, cache read, output."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.00, 5.00, 0.20, 20.00),
    "claude-sonnet-5-5": (2.00, 2.50, 0.10, 10.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),   # prompts up to 100,000 tokens
}
# Unknown model: price it like the dearest one listed so the budget stops early, not late.
FALLBACK_PRICE = (10.00, 12.50, 1.00, 50.00)


def price_usage(model: str, usage: Any) -> float:
    p_in, p_write, p_read, p_out = PRICES.get(model, FALLBACK_PRICE)
    n_in = getattr(usage, "input_tokens", 0) or 0
    n_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    n_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    n_out = getattr(usage, "output_tokens", 0) or 0
    return (n_in * p_in + n_write * p_write + n_read * p_read + n_out * p_out) / 1_000_000


@dataclass
class CostMeter:
    budget_usd: float
    spent_usd: float = 0.0
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0

    @property
    def exhausted(self) -> bool:
        return self.spent_usd >= self.budget_usd

    def add(self, model: str, usage: Any) -> float:
        cost = price_usage(model, usage)
        self.spent_usd += cost
        self.calls += 1
        self.input_tokens += (getattr(usage, "input_tokens", 0) or 0) + (
            getattr(usage, "cache_creation_input_tokens", 0) or 0)
        self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        self.cache_read_tokens += getattr(usage, "cache_read_input_tokens", 0) or 0
        return cost

    def summary(self) -> dict[str, float | int]:
        return {"spent_usd": round(self.spent_usd, 4), "budget_usd": self.budget_usd,
                "calls": self.calls, "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens, "cache_read_tokens": self.cache_read_tokens}
