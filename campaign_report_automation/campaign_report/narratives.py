from __future__ import annotations

import logging
from typing import Any

from .ai_narratives import GeminiNarrativeGenerator, NarrativeGenerationError
from .config import ReportConfig
from .formatting import compact_number, money, money_compact, percent


LOGGER = logging.getLogger(__name__)


def build_narratives(
    report_data: dict[str, Any],
    config: ReportConfig,
    *,
    use_ai: bool = True,
    require_ai: bool = False,
    narrative_generator: Any | None = None,
) -> dict[str, Any]:
    overview = report_data["Campaign Overview"]
    performance = report_data["Campaign Performance"]
    currency = overview["Currency"]
    best_platform, best_format, best_metrics = best_format_by_reach(report_data)
    is_livestream = overview.get("Campaign Type") == "TikTok Livestream"
    benchmark_cfg = {
        "err": config.livestream_benchmark_err if is_livestream else config.benchmark_err,
        "erf": config.livestream_benchmark_erf if is_livestream else config.benchmark_erf,
        "cpe": config.livestream_benchmark_cpe if is_livestream else config.benchmark_cpe,
        "cpr": config.livestream_benchmark_cpr if is_livestream else config.benchmark_cpr,
    }

    narratives = {
        "summary": summary_lines(performance, currency, benchmark_cfg),
        "why_performed_well": why_performed_well(overview["Name"], report_data),
        "benchmark_rows": benchmark_rows(performance, currency, config, benchmark_cfg),
        "key_takeaways": key_takeaways(report_data, config, benchmark_cfg),
        "recommendations": recommendation_section(report_data),
        "next_steps": next_steps(report_data, config),
        "metric_definitions": metric_definitions(),
        "narrative_source": "deterministic",
    }
    if not use_ai:
        return narratives

    generator = narrative_generator
    if generator is None:
        generator = GeminiNarrativeGenerator.from_environment(required=require_ai)
    if generator is None:
        LOGGER.info(
            "GEMINI_API_KEY is not configured; using deterministic report narratives."
        )
        return narratives

    try:
        generated = generator.generate(report_data)
    except NarrativeGenerationError:
        if require_ai:
            raise
        LOGGER.exception(
            "Gemini narrative generation failed; using deterministic report narratives."
        )
        return narratives

    narratives["why_performed_well"] = [
        (item["heading"], item["body"])
        for item in generated["why_performed_well"]
    ]
    narratives["key_takeaways"] = [
        (item["heading"], item["body"])
        for item in generated["key_takeaways"]
    ]
    narratives["recommendations"] = {
        "what_worked": generated["what_you_did_best"],
        "table": [
            [
                item["strategy_pillar"],
                item["recommendation"],
                item["reasoning"],
            ]
            for item in generated["recommendations"]
        ],
    }
    narratives["narrative_source"] = "gemini"
    return narratives


def best_format_by_reach(report_data: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    best: tuple[str, str, dict[str, Any]] = ("", "", {})
    for platform, formats in report_data["Format-wise Performance"].items():
        for promo_format, metrics in formats.items():
            if metrics.get("Total Reach", 0) > best[2].get("Total Reach", -1):
                best = (platform, promo_format, metrics)
    return best


def summary_lines(
    performance: dict[str, Any],
    currency: str,
    benchmark_cfg: dict[str, tuple[float, float]],
) -> list[str]:
    label, value_text = best_metric_against_benchmark(
        performance, currency, benchmark_cfg
    )
    return [
        (
            "The campaign delivered impressive results, achieving a total reach of "
            f"{compact_number(performance['Total Reach'])} and an outstanding {label} of "
            f"{value_text}—a clear indicator of strong audience engagement and connection."
        )
    ]


def best_metric_against_benchmark(
    performance: dict[str, Any],
    currency: str,
    benchmark_cfg: dict[str, tuple[float, float]],
) -> tuple[str, str]:
    """Return the KPI performing best against the favorable benchmark boundary."""
    candidates = [
        (
            "Cost Per Reach",
            float(performance["Cost Per Reach (CPR)"]),
            benchmark_cfg["cpr"],
            False,
            "money",
        ),
        (
            "Cost Per Engagement",
            float(performance["Cost Per Engagement (CPE)"]),
            benchmark_cfg["cpe"],
            False,
            "money",
        ),
        (
            "Avg. Engagement Rate By Reach",
            float(performance["Engagement Rate By Reach"]),
            benchmark_cfg["err"],
            True,
            "percent",
        ),
        (
            "Avg. Engagement Rate By Followers",
            float(performance["Engagement Rate By Follower"]),
            benchmark_cfg["erf"],
            True,
            "percent",
        ),
    ]

    ranked: list[tuple[float, int, str, float, str]] = []
    for order, (label, value, benchmark, higher_is_better, value_type) in enumerate(candidates):
        if not higher_is_better and value <= 0:
            continue
        favorable_boundary = benchmark[1] if higher_is_better else benchmark[0]
        if favorable_boundary <= 0:
            score = value if higher_is_better else 1 / value
        else:
            score = (
                value / favorable_boundary
                if higher_is_better
                else favorable_boundary / value
            )
        ranked.append((score, -order, label, value, value_type))

    if not ranked:
        return "Avg. Engagement Rate By Reach", percent(
            performance["Engagement Rate By Reach"]
        )

    _, _, label, value, value_type = max(ranked)
    value_text = money(value, currency, 2) if value_type == "money" else percent(value)
    return label, value_text


def why_performed_well(campaign_name: str, report_data: dict[str, Any]) -> list[tuple[str, str]]:
    titles = " ".join(
        title.lower()
        for formats in report_data["Format-wise Performance"].values()
        for metrics in formats.values()
        for title in metrics.get("Job Titles", [])
    )
    rules = [
        (
            ("family", "child", "home", "parent", "household"),
            "Relatable Audience Pain Points",
            "Content themes mapped to everyday household needs, making the message easier for viewers to connect with.",
        ),
        (
            ("lifestyle", "routine", "comfort", "experience", "upgrade"),
            "Lifestyle-Driven Storytelling",
            "Creators framed the product around daily-life benefits rather than relying only on product specifications.",
        ),
        (
            ("luxury", "premium", "japanese", "smart", "technology"),
            "Premium and Aspirational Positioning",
            "The messaging highlighted quality, technology, and upgrade value, strengthening audience interest.",
        ),
        (
            ("feature", "clean", "hygiene", "flush", "sanit", "benefit"),
            "Clear Product Benefit Communication",
            "Functional benefits were translated into practical consumer value that audiences could understand quickly.",
        ),
        (
            ("sale", "discount", "promo", "offer", "savings"),
            "Promotional Urgency",
            "Offer-led messaging gave audiences a concrete reason to consider action during the campaign window.",
        ),
    ]
    insights = [(heading, body) for keywords, heading, body in rules if any(keyword in titles for keyword in keywords)]
    fallback_insights = [
        (
            "Consistent Creator Execution",
            "The campaign generated reportable reach and engagement across eligible submitted content.",
        ),
        (
            "Clear Campaign Message",
            "The supplied content titles show a focused campaign proposition carried across creator executions.",
        ),
        (
            "Multiple Creative Entry Points",
            "Creators used varied content angles while keeping the campaign subject recognizable.",
        ),
        (
            "Measurable Audience Response",
            "The reported reach and engagement provide evidence that audiences interacted with the campaign content.",
        ),
        (
            "Creator-Led Communication",
            "The campaign used creator content to translate the campaign message into audience-facing stories.",
        ),
        (
            "Repeatable Content Foundation",
            "The combination of content themes and performance data creates a useful baseline for future testing.",
        ),
    ]
    for insight in fallback_insights:
        if len(insights) >= 6:
            break
        if insight not in insights:
            insights.append(insight)
    return insights[:6]


def benchmark_rows(performance: dict[str, Any], currency: str, config: ReportConfig, benchmark_cfg: dict[str, tuple[float, float]] | None = None) -> list[list[str]]:
    benchmark_cfg = benchmark_cfg or {
        "err": config.benchmark_err,
        "erf": config.benchmark_erf,
        "cpe": config.benchmark_cpe,
        "cpr": config.benchmark_cpr,
    }
    return [
        [
            "Avg. Influencers' Viewers Engagement Rate",
            percent(performance["Engagement Rate By Reach"]),
            f"~{benchmark_cfg['err'][0]:g}-{benchmark_cfg['err'][1]:g}%",
            benchmark_sentence("ERR", performance["Engagement Rate By Reach"], benchmark_cfg["err"], higher_is_better=True),
        ],
        [
            "Avg. Influencers' Followers Engagement Rate",
            percent(performance["Engagement Rate By Follower"]),
            f"~{benchmark_cfg['erf'][0]:g}-{benchmark_cfg['erf'][1]:g}%",
            benchmark_sentence("FER", performance["Engagement Rate By Follower"], benchmark_cfg["erf"], higher_is_better=True),
        ],
        [
            "Cost per Engagement",
            money(performance["Cost Per Engagement (CPE)"], currency, 2),
            f"{currency} {benchmark_cfg['cpe'][0]:.2f}-{benchmark_cfg['cpe'][1]:.2f}",
            benchmark_sentence("CPE", performance["Cost Per Engagement (CPE)"], benchmark_cfg["cpe"], higher_is_better=False, currency=currency),
        ],
        [
            "Cost per Reach",
            money(performance["Cost Per Reach (CPR)"], currency, 2),
            f"{currency} {benchmark_cfg['cpr'][0]:.2f}-{benchmark_cfg['cpr'][1]:.2f}",
            benchmark_sentence("CPR", performance["Cost Per Reach (CPR)"], benchmark_cfg["cpr"], higher_is_better=False, currency=currency),
        ],
    ]


def benchmark_sentence(
    label: str,
    value: float,
    benchmark: tuple[float, float],
    higher_is_better: bool,
    currency: str | None = None,
) -> str:
    low, high = benchmark
    value_text = money(value, currency, 2) if currency else percent(value)
    if low <= value <= high:
        return f"The campaign's {value_text} {label} sits within the benchmark range, indicating performance in line with expected market norms."
    if higher_is_better and value > high:
        return f"The campaign's {value_text} {label} is above benchmark, indicating stronger-than-expected audience response."
    if not higher_is_better and value < low:
        return f"The campaign's {value_text} {label} outperforms benchmark, indicating efficient media spend."
    if higher_is_better:
        return f"The campaign's {value_text} {label} is below benchmark, indicating room to improve content resonance."
    return f"The campaign's {value_text} {label} is above benchmark, indicating room to improve cost efficiency."


def key_takeaways(report_data: dict[str, Any], config: ReportConfig, benchmark_cfg: dict[str, tuple[float, float]] | None = None) -> list[tuple[str, str]]:
    performance = report_data["Campaign Performance"]
    platform, promo_format, metrics = best_format_by_reach(report_data)
    total_reach = performance["Total Reach"] or 1
    share = metrics.get("Total Reach", 0) / total_reach * 100 if metrics else 0
    benchmark_cfg = benchmark_cfg or {
        "err": config.benchmark_err,
        "cpr": config.benchmark_cpr,
    }
    takeaways: list[tuple[str, str]] = [
        (
            "Strong Audience Reach",
            f"The campaign delivered {compact_number(performance['Total Reach'])} total reach across {report_data['Campaign Overview']['Pieces of Content Submitted']} submitted content pieces.",
        )
    ]
    if metrics:
        takeaways.append(
            (
                f"{platform} {promo_format} Led Performance",
                f"{platform} {promo_format} generated {share:.0f}% of total reach, making it the leading format in this campaign.",
            )
        )
    takeaways.append(
        (
            "Viewer Engagement Was Measurable",
            f"Average Engagement Rate By Reach reached {percent(performance['Engagement Rate By Reach'])}, providing a clear view of interaction relative to reach.",
        )
    )
    takeaways.extend(
        [
            (
                "Creator-Audience Response Was Trackable",
                f"Average Engagement Rate By Follower was {percent(performance['Engagement Rate By Follower'])}, enabling comparison of interaction against creator audience size.",
            ),
            (
                "Reach Efficiency Was Quantified",
                f"Cost Per Reach was {money(performance['Cost Per Reach (CPR)'], report_data['Campaign Overview']['Currency'], 2)} against the configured benchmark range.",
            ),
            (
                "Engagement Efficiency Was Quantified",
                f"Cost Per Engagement was {money(performance['Cost Per Engagement (CPE)'], report_data['Campaign Overview']['Currency'], 2)}, creating a baseline for future allocation decisions.",
            ),
        ]
    )
    if len(takeaways) < 6:
        takeaways.append(
            (
                "Content Volume Supported Learning",
                f"The campaign reported {report_data['Campaign Overview']['Pieces of Content Submitted']} content pieces that can inform future creative testing.",
            )
        )
    return takeaways[:6]


def recommendation_section(report_data: dict[str, Any]) -> dict[str, Any]:
    platform, promo_format, _ = best_format_by_reach(report_data)
    what_worked = [
        f"Prioritized {platform} {promo_format} as the top reach driver." if platform else "Activated content that generated measurable reach and engagement.",
        "Used creator-led storytelling to translate the campaign message into audience-facing content.",
        "Maintained consistent campaign communication across submitted content.",
        "Generated measurable reach and engagement that can guide future creative decisions.",
        "Captured post-level performance data needed to compare content and cost efficiency.",
    ]
    if report_data["Campaign Overview"].get("Campaign Type") == "TikTok Livestream":
        return {"what_worked": what_worked, "table": []}
    return {
        "what_worked": what_worked,
        "table": [
            ["Creator Strategy", "Retain top-performing creator profiles and add adjacent audience segments.", "Builds on proven reach while expanding audience relevance."],
            ["Content Evolution", "Repeat the strongest format and test one new creative angle.", "Protects the validated format while creating learnings for the next campaign."],
            ["Educational Content", "Add concise benefit-led explainers tied to product or offer details.", "Improves clarity for audiences who need more context before consideration."],
            ["Platform Mix", f"Use {platform or 'the best-performing platform'} as the baseline allocation and monitor secondary platforms closely.", "Keeps budget aligned with observed performance."],
            ["Measurement", "Keep post URLs, followers, reach, and engagement complete for every content item.", "Ensures the next report can be generated without manual reconciliation."],
        ],
    }


def next_steps(report_data: dict[str, Any], config: ReportConfig) -> dict[str, Any]:
    performance = report_data["Campaign Performance"]
    platform, promo_format, _ = best_format_by_reach(report_data)
    reach_low = int(performance["Total Reach"] * config.projection_reach_multiplier[0])
    reach_high = int(performance["Total Reach"] * config.projection_reach_multiplier[1])
    engagement_low = int(performance["Total Engagement"] * config.projection_engagement_multiplier[0])
    engagement_high = int(performance["Total Engagement"] * config.projection_engagement_multiplier[1])
    return {
        "lead": (
            f"Given the campaign's observed reach efficiency, increasing the budget to "
            f"{money_compact(config.next_budget_min, report_data['Campaign Overview']['Currency'])} to "
            f"{money_compact(config.next_budget_max, report_data['Campaign Overview']['Currency'])} should be evaluated against the same content mix and creator quality controls."
        ),
        "allocation": f"Allocate incremental spend first to {platform} {promo_format}, then expand only where early content performance remains within benchmark.",
        "projected_reach": f"{compact_number(reach_low)}-{compact_number(reach_high)} total reach, using the configured scaling multiplier.",
        "projected_engagement": f"{compact_number(engagement_low)}-{compact_number(engagement_high)} total engagements, assuming engagement quality holds.",
    }


def metric_definitions() -> list[tuple[str, str]]:
    return [
        (
            "Total Reach",
            "Represents the total number of views across all posts, including repeated views. "
            "This metric reflects overall content exposure but does not count unique viewers.",
        ),
        (
            "Cost Per Reach (CPR)",
            "Total campaign spend divided by the number of views. Measures the efficiency "
            "of budget allocation in driving visibility.",
        ),
        (
            "Cost Per Engagement (CPE)",
            "Total campaign spend divided by total engagements. Reflects the cost efficiency "
            "of driving meaningful interactions.",
        ),
        (
            "Average Influencers’ Engagement Rate by Reach (ERR)",
            "The ratio of total engagement to total reach. Indicates how effectively content "
            "captures viewers’ attention.",
        ),
        (
            "Average Influencers’ Engagement Rate by Follower (ERF)",
            "The ratio of total engagement to total influencer follower count at the time of "
            "reporting. Measures content resonance relative to influencer audience size.",
        ),
    ]
