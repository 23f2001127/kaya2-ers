"""Templated rationales (golden rule 15): text is rendered from computed numbers, never free-form LLM text."""

from __future__ import annotations


def format_money(x: float) -> str:
    sign = "-" if x < 0 else ""
    a = abs(x)
    if a >= 1e6:
        return f"{sign}${a / 1e6:.2f}M"
    if a >= 1e3:
        return f"{sign}${a / 1e3:.0f}k"
    return f"{sign}${a:,.0f}"


def format_days(x: float) -> str:
    d = round(x)
    return f"{d} day" + ("" if abs(d) == 1 else "s")


def format_pct(x: float, digits: int = 0) -> str:
    return f"{100 * x:.{digits}f}%"


def format_mult(m: float) -> str:
    return f"×{m:.2f} ({'+' if m >= 1 else '−'}{abs(m - 1) * 100:.0f}%)"


def render(template: str, **values) -> str:
    """str.format with a guard that every placeholder is supplied (no silent blanks)."""
    return template.format(**values)
