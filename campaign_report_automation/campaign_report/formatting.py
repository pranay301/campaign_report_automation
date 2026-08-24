from __future__ import annotations

import math
import re


def slugify(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9]+", "_", value.strip().lower())
    return re.sub(r"_+", "_", value).strip("_") or "campaign"


def compact_number(value: float | int) -> str:
    value = float(value)
    abs_value = abs(value)
    if abs_value >= 1_000_000:
        return trim_decimal(value / 1_000_000, 1) + "M"
    if abs_value >= 1_000:
        return trim_decimal(value / 1_000, 1) + "K"
    return str(int(value)) if value.is_integer() else trim_decimal(value, 2)


def trim_decimal(value: float, places: int) -> str:
    text = f"{value:.{places}f}"
    return text.rstrip("0").rstrip(".")


def money(value: float, currency: str, places: int = 0) -> str:
    if places == 0:
        return f"{currency} {int(round(value))}"
    return f"{currency} {value:.{places}f}"


def money_compact(value: float, currency: str) -> str:
    if abs(value) >= 1000:
        return f"{currency} {compact_number(value)}"
    return money(value, currency, 0)


def percent(value: float) -> str:
    return f"{value:.2f}%"


def metric_status(reach: int, cpe: float, err: float, high_reach: int, efficient_cpe: float, strong_err: float) -> str:
    labels = []
    if reach >= high_reach:
        labels.append("High Reach")
    if cpe <= efficient_cpe:
        labels.append("Efficient Spend")
    if err >= strong_err:
        labels.append("High Engagement")
    return " with ".join(labels) if labels else "Quality Reach"


def ceil_to_nearest(value: float, step: int) -> int:
    return int(math.ceil(value / step) * step)
