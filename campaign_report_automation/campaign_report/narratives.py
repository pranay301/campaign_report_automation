from __future__ import annotations

import logging
import math
from datetime import date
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
    places: int = 2,
) -> str:
    low, high = benchmark
    value_text = money(value, currency, places) if currency else percent(value)
    metric = label.strip().upper()
    within_benchmark = low <= value <= high

    if metric == "ERR":
        if within_benchmark:
            return (
                f"A {value_text} engagement rate by reach reflects healthy audience interaction, "
                "showing that the content successfully captured attention and encouraged meaningful engagement."
            )
        if value > high:
            return (
                f"At {value_text}, engagement by reach exceeded the benchmark, highlighting strong "
                "content resonance and highly responsive audience interest."
            )
        return (
            f"While {value_text} sits below the benchmark, the campaign still generated valuable "
            "audience interactions, providing a strong foundation to further strengthen content engagement."
        )

    if metric in {"ERF", "FER"}:
        if within_benchmark:
            return (
                f"The {value_text} follower engagement rate demonstrates solid creator-audience "
                "alignment, with followers actively responding to the sponsored content."
            )
        if value > high:
            return (
                f"With a {value_text} engagement rate, the campaign outperformed the benchmark, "
                "showcasing strong creator influence and excellent audience responsiveness."
            )
        return (
            f"At {value_text}, follower engagement was below the benchmark, while still showing "
            "encouraging audience interest and clear potential to drive stronger interactions."
        )

    if metric == "CPE":
        if within_benchmark:
            return (
                f"A {value_text} CPE sits within benchmark, reflecting a balanced investment in "
                "generating quality and meaningful audience interactions."
            )
        if value < low:
            return (
                f"At {value_text}, the campaign achieved a CPE below the industry benchmark, still "
                "demonstrating efficient budget utilization while driving valuable audience interactions."
            )
        return (
            f"While {value_text} is above benchmark, the campaign successfully delivered quality "
            "engagements, with opportunities to further optimize efficiency in future activations."
        )

    if metric == "CPR":
        if within_benchmark:
            return (
                f"At {value_text}, cost per reach remained within benchmark, demonstrating efficient "
                "budget utilization and competitive audience delivery."
            )
        if value < low:
            return (
                f"At {value_text}, the campaign delivered a cost per reach below the industry "
                "benchmark, still demonstrating efficient budget utilization and strong value in audience delivery."
            )
        return (
            f"While {value_text} sits above benchmark, the campaign successfully expanded audience "
            "visibility, creating opportunities to further enhance reach efficiency in future campaigns."
        )

    if within_benchmark:
        return f"The campaign's {value_text} {label} sits within the benchmark range."
    if higher_is_better and value > high or not higher_is_better and value < low:
        return f"The campaign's {value_text} {label} outperformed the benchmark."
    return f"The campaign's {value_text} {label} did not meet the benchmark range."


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
        f"Top Reach Driver: Prioritized {platform} {promo_format} based on observed reach." if platform else "Audience Delivery: Activated content that generated measurable reach and engagement.",
        "Creator Storytelling: Used creator-led communication to translate the campaign message into audience-facing content.",
        "Message Consistency: Maintained recognizable campaign communication across submitted content.",
        "Measurable Response: Generated reach and engagement data that can guide future creative decisions.",
        "Performance Measurement: Captured post-level results needed to compare content and cost efficiency.",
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


def next_steps(
    report_data: dict[str, Any],
    config: ReportConfig,
    generated_on: date | None = None,
) -> dict[str, Any]:
    del config  # Livestream projections continue to use the configured legacy ranges.
    overview = report_data["Campaign Overview"]
    performance = report_data["Campaign Performance"]
    currency = overview["Currency"]
    current_budget = float(overview.get("Total Budget") or 0)
    budget_low, budget_high = suggested_budget_range(current_budget)
    creator_strategy = suggested_creator_strategy(
        int(overview.get("Unique Influencers Activated") or 0)
    )
    mix_strategy = suggested_platform_mix(report_data)

    if current_budget > 0:
        low_budget_ratio = budget_low / current_budget
        high_budget_ratio = budget_high / current_budget
    else:
        low_budget_ratio = high_budget_ratio = 1.0

    reach_low_multiplier = min(5.0, max(1.0, low_budget_ratio * 0.75))
    reach_high_multiplier = min(8.0, max(reach_low_multiplier, high_budget_ratio * 0.90))
    engagement_low_multiplier = min(8.0, max(1.0, low_budget_ratio * 0.70))
    engagement_high_multiplier = min(
        15.0, max(engagement_low_multiplier, high_budget_ratio * 0.85)
    )
    reach_low = round_projection(performance["Total Reach"] * reach_low_multiplier)
    reach_high = round_projection(performance["Total Reach"] * reach_high_multiplier)
    engagement_low = round_projection(
        performance["Total Engagement"] * engagement_low_multiplier
    )
    engagement_high = round_projection(
        performance["Total Engagement"] * engagement_high_multiplier
    )
    if performance["Total Reach"]:
        reach_low_multiplier = reach_low / performance["Total Reach"]
        reach_high_multiplier = reach_high / performance["Total Reach"]
    if performance["Total Engagement"]:
        engagement_low_multiplier = engagement_low / performance["Total Engagement"]
        engagement_high_multiplier = engagement_high / performance["Total Engagement"]

    platforms = list(report_data.get("Format-wise Performance", {}))
    platform_text = join_words(platforms) or "The campaign"
    platform_delivery = (
        f"{platform_text} collectively" if len(platforms) > 1 else platform_text
    )
    target_period = suggested_campaign_period(generated_on or date.today())
    budget_text = f"{money_compact(budget_low, currency)}–{compact_number(budget_high)}"
    return {
        "lead": (
            f"Given the campaign’s observed performance, increasing the budget to {budget_text} "
            f"represents a measured scaling opportunity. {platform_delivery} delivered "
            f"{compact_number(performance['Total Reach'])} reach, achieving "
            f"{percent(performance['Engagement Rate By Reach'])} ERR, "
            f"{percent(performance['Engagement Rate By Follower'])} ERF, a Cost per Reach of "
            f"{money(performance['Cost Per Reach (CPR)'], currency, 2)}, and a Cost per "
            f"Engagement of {money(performance['Cost Per Engagement (CPE)'], currency, 2)}."
        ),
        "allocation": (
            f"By {mix_strategy} and {creator_strategy}, the next campaign is projected to achieve:"
        ),
        "projected_reach": (
            f"{compact_number(reach_low)}–{compact_number(reach_high)} total reach "
            f"(~{reach_low_multiplier:.1f}x–{reach_high_multiplier:.1f}x current reach)"
        ),
        "projected_engagement": (
            f"{compact_number(engagement_low)}–{compact_number(engagement_high)} total engagements "
            f"(~{engagement_low_multiplier:.1f}x–{engagement_high_multiplier:.1f}x current "
            f"engagement), while targeting a lower CPE"
        ),
        "in_short": (
            f"if the budget increases to {budget_text} and is allocated using the recommended "
            f"platform, format, and creator mix, it should scale the campaign’s validated "
            f"performance without assuming perfect linear efficiency. We recommend targeting "
            f"the {target_period} period."
        ),
    }


def suggested_budget_range(current_budget: float) -> tuple[float, float]:
    if current_budget <= 10_000:
        return 15_000.0, 25_000.0
    return round_up_to_thousand(current_budget * 2), round_up_to_thousand(
        current_budget * 3
    )


def round_up_to_thousand(value: float) -> float:
    return float(math.ceil(value / 1000) * 1000)


def suggested_creator_strategy(influencer_count: int) -> str:
    if influencer_count < 5:
        return "expanding the creator pool to 8–12 creators"
    if influencer_count < 10:
        return "expanding the creator pool to 10–15 creators"
    return f"maintaining the current creator pool of {influencer_count} creators"


def suggested_platform_mix(report_data: dict[str, Any]) -> str:
    format_wise = report_data.get("Format-wise Performance", {})
    platforms = list(format_wise)
    formats = {
        promo_format
        for platform_formats in format_wise.values()
        for promo_format in platform_formats
    }
    combinations = [
        f"{platform} {promo_format}"
        for platform, platform_formats in format_wise.items()
        for promo_format in platform_formats
    ]
    mix_text = join_words(combinations)

    if len(platforms) == 1 and platforms[0].casefold() == "instagram":
        return f"retaining {mix_text} and adding TikTok Videos"
    if len(platforms) == 1 and platforms[0].casefold() == "tiktok":
        return f"retaining {mix_text} and adding Instagram Reels"
    if len(platforms) >= 2 and len(formats) >= 2:
        return f"maintaining the proven {mix_text} mix"
    if len(platforms) == 1:
        return f"retaining {mix_text} and adding Instagram Reels and TikTok Videos"
    return f"maintaining the {join_words(platforms)} platform mix and testing an additional platform-native format"


def round_projection(value: float) -> int:
    increment = 1000 if value >= 10_000 else 100 if value >= 1_000 else 10
    return int(round(value / increment) * increment)


def suggested_campaign_period(generated_on: date) -> str:
    reference = generated_on if generated_on.day <= 15 else add_months(generated_on, 1)
    start = add_months(reference, 3)
    end = add_months(reference, 4)
    return f"{start.strftime('%B %Y')}–{end.strftime('%B %Y')}"


def add_months(value: date, months: int) -> date:
    month_index = value.year * 12 + value.month - 1 + months
    return date(month_index // 12, month_index % 12 + 1, 1)


def join_words(values: list[str]) -> str:
    values = [str(value) for value in values if str(value)]
    if len(values) < 2:
        return "".join(values)
    if len(values) == 2:
        return " and ".join(values)
    return f"{', '.join(values[:-1])}, and {values[-1]}"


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
            "Total engagement divided by total views, multiplied by 100. "
            "Indicates how effectively content captures viewers’ attention.",
        ),
        (
            "Average Influencers’ Engagement Rate by Follower (ERF)",
            "Total engagement divided by total influencer follower count, multiplied by 100. "
            "Measures content resonance relative to influencer audience size.",
        ),
    ]
