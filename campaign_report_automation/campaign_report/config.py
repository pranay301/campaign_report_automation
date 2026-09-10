from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_REPORTS_DIR = Path(r"D:\campaign\_report\_automation\reports")


@dataclass(frozen=True)
class ReportConfig:
    promotion_statuses: tuple[str, ...]
    supported_platforms: tuple[str, ...]
    supported_formats: tuple[str, ...]
    benchmark_err: tuple[float, float]
    benchmark_erf: tuple[float, float]
    benchmark_cpe: tuple[float, float]
    benchmark_cpr: tuple[float, float]
    livestream_benchmark_err: tuple[float, float]
    livestream_benchmark_erf: tuple[float, float]
    livestream_benchmark_cpe: tuple[float, float]
    livestream_benchmark_cpr: tuple[float, float]
    high_reach_threshold: int
    efficient_cpe_threshold: float
    strong_err_threshold: float
    next_budget_min: float
    next_budget_max: float
    projection_reach_multiplier: tuple[float, float]
    projection_engagement_multiplier: tuple[float, float]

def load_config(path: str | Path | None = None) -> ReportConfig:
    if path is None:
        path = Path(__file__).resolve().parents[1] / "config" / "report_config.json"
    data: dict[str, Any] = json.loads(Path(path).read_text())
    benchmarks = data.get("benchmarks", {})
    livestream = data.get("livestream_benchmarks", benchmarks)
    return ReportConfig(
        promotion_statuses=tuple(data["promotion_statuses"]),
        supported_platforms=tuple(data["supported_platforms"]),
        supported_formats=tuple(data.get("supported_formats", ())),
        benchmark_err=tuple(benchmarks["err"]),
        benchmark_erf=tuple(benchmarks["erf"]),
        benchmark_cpe=tuple(benchmarks["cpe"]),
        benchmark_cpr=tuple(benchmarks["cpr"]),
        livestream_benchmark_err=tuple(livestream.get("err", benchmarks.get("err", (0.0, 0.0)))),
        livestream_benchmark_erf=tuple(livestream.get("erf", benchmarks.get("erf", (0.0, 0.0)))),
        livestream_benchmark_cpe=tuple(livestream.get("cpe", benchmarks.get("cpe", (0.0, 0.0)))),
        livestream_benchmark_cpr=tuple(livestream.get("cpr", benchmarks.get("cpr", (0.0, 0.0)))),
        high_reach_threshold=int(data["thresholds"]["high_reach"]),
        efficient_cpe_threshold=float(data["thresholds"]["efficient_cpe"]),
        strong_err_threshold=float(data["thresholds"]["strong_err"]),
        next_budget_min=float(data["next_campaign"]["budget_min"]),
        next_budget_max=float(data["next_campaign"]["budget_max"]),
        projection_reach_multiplier=tuple(data["next_campaign"]["reach_multiplier"]),
        projection_engagement_multiplier=tuple(data["next_campaign"]["engagement_multiplier"]),
    )
