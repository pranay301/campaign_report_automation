from __future__ import annotations

from collections import defaultdict
from typing import Any

from .config import ReportConfig
from .data_sources import DataSource
from .validation import to_float, validate_campaign_inputs


def build_report_data(
    data_source: DataSource,
    campaign_id: str,
    config: ReportConfig,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    campaign = data_source.get_campaign(campaign_id)
    campaign_object_id = campaign.get("_id") if campaign else None
    raw_promotions = (
        data_source.get_promotions(campaign_object_id, config.promotion_statuses)
        if campaign
        else []
    )
    promotions = filter_promotions_by_status(raw_promotions, config.promotion_statuses)
    promotion_ids = [promo["_id"] for promo in promotions if "_id" in promo]
    raw_latest_stats = (
        data_source.get_latest_stats(campaign_object_id, promotion_ids) if campaign else {}
    )
    eligible_promotion_ids = set(promotion_ids)
    latest_stats = {
        promotion_id: stat
        for promotion_id, stat in raw_latest_stats.items()
        if promotion_id in eligible_promotion_ids
    }

    validate_campaign_inputs(
        campaign,
        promotions,
        latest_stats,
        config.supported_platforms,
        start_date,
        end_date,
        supported_formats=config.supported_formats,
    )
    assert campaign is not None

    followers = data_source.get_latest_followers(
        [
            (promo.get("influencerId"), display_platform_name(promo.get("promoPlatform")))
            for promo in promotions
        ]
    )

    campaign_fee = to_float(campaign.get("campaignAtisfyFee", 0))
    conversion_rate = to_float(campaign.get("currencyConversionRate", 1), 1)
    currency = str(campaign.get("currencyCode") or "SGD").upper()
    campaign_type = classify_campaign_type(campaign, promotions)
    is_livestream_campaign = campaign_type == "TikTok Livestream"
    original_campaign_budget = to_float(
        campaign.get("budget") if is_livestream_campaign else campaign.get("localCurrencyBudget"),
        0.0,
    )
    refund_rows = (
        []
        if is_livestream_campaign
        else data_source.get_campaign_refunds(
            campaign_object_id, str(campaign.get("referenceNumber") or campaign_id)
        )
    )
    refund_usd_amount = sum(
        abs(amount)
        for row in refund_rows
        if (amount := to_float(row.get("usdAmount"))) < 0
    )
    refund_local_amount = (
        refund_usd_amount / conversion_rate if not is_livestream_campaign else 0.0
    )
    campaign_budget = original_campaign_budget - refund_local_amount
    is_boosting_opted = campaign_type == "Organic Campaign"
    boosting_budget = (
        to_float((campaign.get("boostingDetails") or {}).get("localCurrencyBudget"), 0.0)
        if is_boosting_opted
        else 0.0
    )
    organic_budget = (
        original_campaign_budget if is_boosting_opted else 0.0
    )
    if is_boosting_opted:
        campaign_budget = original_campaign_budget + boosting_budget
    promotion_types = {
        _normalize_promotion_type(promo.get("type"))
        for promo in promotions
        if _normalize_promotion_type(promo.get("type"))
    }
    is_cross_post_sub_campaign = campaign_type == "Cross-Posted & Sub post Campaign"
    livestream_promotion_count = sum(
        1
        for promo in promotions
        if str(promo.get("promoPlatform", "")).lower() == "tiktok"
        and str(promo.get("promoFormat", "")).lower() == "livestream"
    )

    promo_meta: dict[Any, dict[str, Any]] = {}
    unique_influencers = set()
    platforms: set[str] = set()
    formats: set[str] = set()
    platform_format_counts: dict[tuple[str, str], int] = defaultdict(int)
    platform_format_spend: dict[tuple[str, str], float] = defaultdict(float)
    platform_format_titles: dict[tuple[str, str], list[str]] = defaultdict(list)
    post_type_counts: dict[str, int] = defaultdict(int)
    post_type_spend: dict[str, float] = defaultdict(float)
    post_type_platforms: dict[str, set[str]] = defaultdict(set)
    post_type_formats: dict[str, set[str]] = defaultdict(set)
    promotion_spend: dict[Any, float] = {}
    for promo in promotions:
        is_tiktok_livestream_promotion = (
            str(promo.get("promoPlatform", "")).lower() == "tiktok"
            and str(promo.get("promoFormat", "")).lower() == "livestream"
        )
        if is_livestream_campaign and is_tiktok_livestream_promotion:
            campaign_spend = campaign_budget / conversion_rate if conversion_rate else campaign_budget
            spend = campaign_spend / livestream_promotion_count if livestream_promotion_count else 0
        else:
            spend = spend_from_earnings(
                to_float(promo.get("earnings")), campaign_fee, conversion_rate
            )
        promotion_spend[promo["_id"]] = spend

    calculated_spend = sum(promotion_spend.values())
    reconciliation_target = organic_budget if is_boosting_opted else campaign_budget
    if (
        not is_livestream_campaign
        and promotions
        and calculated_spend < reconciliation_target - 0.01
    ):
        additional_spend = (reconciliation_target - calculated_spend) / len(promotions)
        promotion_spend = {
            promotion_id: spend + additional_spend
            for promotion_id, spend in promotion_spend.items()
        }

    total_spend = 0.0

    for promo in promotions:
        platform = display_platform_name(promo.get("promoPlatform"))
        promo_format = display_breakdown_format_name(promo.get("promoFormat"))
        post_type = _normalize_promotion_type(promo.get("type"))
        spend = promotion_spend[promo["_id"]]
        total_spend += spend
        unique_influencers.add(promo.get("influencerId"))
        platforms.add(platform)
        formats.add(promo_format)
        key = (platform, promo_format)
        platform_format_counts[key] += 1
        platform_format_spend[key] += spend
        if post_type in {"cross-post", "sub"}:
            post_type_counts[post_type] += 1
            post_type_spend[post_type] += spend
            post_type_platforms[post_type].add(platform)
            post_type_formats[post_type].add(promo_format)
        if promo.get("jobTitle"):
            platform_format_titles[key].append(str(promo["jobTitle"]).strip())
        promo_meta[promo["_id"]] = {
            "platform": platform,
            "format": promo_format,
            "url": promotion_report_url(promo),
            "creatorLabel": promotion_creator_label(promo),
            "influencerId": promo.get("influencerId"),
            "spend": spend,
            "postType": post_type,
        }

    total_views = sum(int(to_float(stat.get("views"))) for stat in latest_stats.values())
    total_engagement = sum(int(to_float(stat.get("engagement"))) for stat in latest_stats.values())
    total_impact = sum(round(to_float(stat.get("promotionalImpactScore", 0))) for stat in latest_stats.values())
    total_followers = 0.0

    influencer_rows = []
    grouped_stats: dict[tuple[str, str], dict[str, Any]] = {}
    grouped_post_type_stats: dict[str, dict[str, Any]] = {}
    for promotion_id, stat in latest_stats.items():
        meta = promo_meta[promotion_id]
        key = (meta["platform"], meta["format"])
        views_count = int(to_float(stat.get("views")))
        engagement_count = int(to_float(stat.get("engagement")))
        follower_count = followers.get((meta["influencerId"], meta["platform"]), 0)
        total_followers += follower_count
        grouped = grouped_stats.setdefault(
            key,
            {
                "spent": platform_format_spend[key],
                "totalImpactScore": 0,
                "totalViews": 0,
                "totalEngagement": 0,
                "totalFollowers": 0,
            },
        )
        grouped["totalImpactScore"] += round(to_float(stat.get("promotionalImpactScore", 0)))
        grouped["totalViews"] += views_count
        grouped["totalEngagement"] += engagement_count
        grouped["totalFollowers"] += follower_count

        if meta["postType"] in {"cross-post", "sub"}:
            post_group = grouped_post_type_stats.setdefault(
                meta["postType"],
                {
                    "spent": post_type_spend[meta["postType"]],
                    "totalViews": 0,
                    "totalEngagement": 0,
                    "totalFollowers": 0,
                },
            )
            post_group["totalViews"] += views_count
            post_group["totalEngagement"] += engagement_count
            post_group["totalFollowers"] += follower_count

        err_percentage = rate_percent(engagement_count, views_count)
        erf_percentage = rate_percent(engagement_count, follower_count)
        influencer_rows.append(
            {
                "jobUrl": meta["url"],
                "profile_url": meta["url"],
                "creator_username": meta["creatorLabel"],
                "followers": follower_count,
                "views": views_count,
                "impactScore": round(to_float(stat.get("promotionalImpactScore", 0))),
                "engagement": engagement_count,
                "likes": int(to_float(stat.get("reactions", stat.get("likes", 0)))),
                "comments": int(to_float(stat.get("comments", 0))),
                "shares": int(to_float(stat.get("shares", stat.get("reposts", 0)))),
                "total_engagement": engagement_count,
                "engagementRateByFollowers": erf_percentage,
                "engagementRateByViews": err_percentage,
                "engagement_rate_by_followers": erf_percentage,
                "engagement_rate_by_views": err_percentage,
                "platform": meta["platform"],
                "format": meta["format"],
                "postType": meta["postType"],
            }
        )

    campaign_err = rate_percent(total_engagement, total_views)
    campaign_erf = rate_percent(total_engagement, total_followers)

    format_wise: dict[str, dict[str, Any]] = {}
    for (platform, promo_format), stats in sorted(grouped_stats.items()):
        format_wise.setdefault(platform, {})[promo_format] = {
            "Budget": stats["spent"],
            "Content Posted": platform_format_counts[(platform, promo_format)],
            "Total Reach": stats["totalViews"],
            "Total Impact Score": stats["totalImpactScore"],
            "Total Engagement": stats["totalEngagement"],
            "Engagement Rate By Reach": rate_percent(stats["totalEngagement"], stats["totalViews"]),
            "Engagement Rate By Follower": rate_percent(
                stats["totalEngagement"], stats["totalFollowers"]
            ),
            "Cost Per Reach (CPR)": safe_divide(stats["spent"], stats["totalViews"]),
            "Cost Per Engagement (CPE)": safe_divide(stats["spent"], stats["totalEngagement"]),
            "Job Titles": platform_format_titles[(platform, promo_format)],
        }

    post_type_performance: dict[str, dict[str, Any]] = {}
    for post_type, stats in sorted(grouped_post_type_stats.items()):
        post_type_performance[post_type] = {
            "Budget": stats["spent"],
            "Content Posted": post_type_counts[post_type],
            "Total Reach": stats["totalViews"],
            "Total Engagement": stats["totalEngagement"],
            "Engagement Rate By Reach": rate_percent(stats["totalEngagement"], stats["totalViews"]),
            "Engagement Rate By Follower": rate_percent(
                stats["totalEngagement"], stats["totalFollowers"]
            ),
            "Cost Per Reach (CPR)": safe_divide(stats["spent"], stats["totalViews"]),
            "Cost Per Engagement (CPE)": safe_divide(stats["spent"], stats["totalEngagement"]),
            "Platforms": join_display(
                sorted(
                    {display_platform_name(value) for value in post_type_platforms[post_type]},
                    key=str.casefold,
                )
            ),
            "Formats": join_display(
                sorted(
                    {display_promo_format_name(value) for value in post_type_formats[post_type]},
                    key=str.casefold,
                )
            ),
        }

    overview_platform = join_display(
        sorted({display_platform_name(value) for value in platforms}, key=str.casefold)
    )
    overview_formats = join_display(
        sorted({display_promo_format_name(value) for value in formats}, key=str.casefold)
    )
    content_display: str | int = len(promotions)
    if is_cross_post_sub_campaign:
        overview_platform = join_display(
            [
                *sorted({
                    f"{display_platform_name(platform)} (Cross-Post)"
                    for platform in post_type_platforms["cross-post"]
                }, key=str.casefold),
                *sorted({
                    f"{display_platform_name(platform)} (Sub-Post)"
                    for platform in post_type_platforms["sub"]
                }, key=str.casefold),
            ]
        )
        content_display = (
            f"{len(promotions)} ({post_type_counts['cross-post']} Cross-Post, "
            f"{post_type_counts['sub']} Sub-Post)"
        )

    overview = {
        "Name": campaign.get("name", ""),
        "Goal": campaign.get("goal", {}).get("type", ""),
        "Platform": overview_platform,
        "Total Budget": campaign_budget,
        "Organic Budget": organic_budget if is_boosting_opted else None,
        "Boosting Budget": boosting_budget if is_boosting_opted else None,
        "Is Boosting Opted": is_boosting_opted,
        "Currency": currency,
        "Formats": overview_formats,
        "Unique Influencers Activated": len(unique_influencers),
        "Pieces of Content Submitted": len(promotions),
        "Pieces of Content Display": content_display,
        "Start Date": start_date or campaign.get("startDate"),
        "End Date": end_date or campaign.get("endDate"),
        "Campaign Type": campaign_type,
    }

    livestream_demographics = []
    if is_livestream_campaign:
        durations = [promo.get("livestream_duration_hours") for promo in promotions]
        overview["Average Livestream Duration"] = (
            sum(to_float(value) for value in durations) / len(durations)
            if durations and all(value not in (None, "") for value in durations) else None
        )
    influencer_performance = []
    total_live_impressions = 0
    total_gmv = 0.0
    total_items_sold = 0
    total_sku_orders = 0
    if is_livestream_campaign:
        for promo in promotions:
            stat = latest_stats.get(promo.get("_id"), {})
            platform = display_platform_name(promo.get("promoPlatform"))
            influencer_id = promo.get("influencerId")
            followers_count = to_float(promo.get("followers"), 0) or to_float(
                followers.get((influencer_id, platform)), 0
            )
            views_count = to_float(promo.get("views"), 0) or to_float(stat.get("views"), 0)
            likes_count = to_float(promo.get("likes"), 0)
            comments_count = to_float(promo.get("comments"), 0)
            shares_count = to_float(promo.get("shares"), 0)
            total_engagement_count = likes_count + comments_count + shares_count
            if total_engagement_count == 0:
                total_engagement_count = to_float(stat.get("engagement"), 0)
            live_impressions = to_float(promo.get("live_impression"), 0)
            is_follower_count = to_float(promo.get("is_follower"), 0)
            non_follower_count = to_float(promo.get("non_follower"), 0)
            total_customers = is_follower_count + non_follower_count
            
            # Calculate percentages
            fw_percentage = (is_follower_count / total_customers * 100) if total_customers > 0 else 0
            nfw_percentage = (non_follower_count / total_customers * 100) if total_customers > 0 else 0
            
            # Calculate cost per reach and cost per engagement
            promo_budget = to_float(promo.get("campaign_budget"), campaign_budget)
            cost_per_reach = safe_divide(promo_budget, views_count)
            cost_per_engagement = safe_divide(promo_budget, total_engagement_count)
            
            # Compute rates from raw counts so cached Excel formula decimals cannot
            # be mistaken for already-normalized percentages.
            engagement_rate_by_followers = rate_percent(total_engagement_count, followers_count)
            engagement_rate_by_views = rate_percent(total_engagement_count, views_count)
            total_live_impressions += int(live_impressions)
            total_gmv += to_float(promo.get("total_gmv"), 0)
            total_items_sold += int(to_float(promo.get("items_sold"), 0))
            total_sku_orders += int(to_float(promo.get("customer_order_count"), 0))
            
            # GMV table data
            livestream_demographics.append(
                {
                    "creator_name": str(promo.get("creatorName") or promo.get("influencerId") or ""),
                    "creator_username": str(promo.get("creatorUsername") or promo.get("creatorName") or ""),
                    "profile_url": promotion_report_url(promo),
                    "country": str(promo.get("country") or "SG"),
                    "customer_age_group": str(promo.get("customer_age_group") or "-"),
                    "customer_gender": str(promo.get("customer_gender") or "-"),
                    "followers": followers_count,
                    "followers_percentage": fw_percentage,
                    "non_followers_percentage": nfw_percentage,
                    "items_sold": to_float(promo.get("items_sold"), 0),
                    "average_selling_price": to_float(promo.get("average_selling_price"), 0),
                    "customer_order_count": to_float(promo.get("customer_order_count"), 0),
                    "total_gmv": to_float(promo.get("total_gmv"), 0),
                    "campaign_budget": promo_budget,
                    "cost_per_reach": cost_per_reach,
                    "cost_per_engagement": cost_per_engagement,
                }
            )
            
            # Influencer Performance table data
            influencer_performance.append(
                {
                    "creator_name": str(promo.get("creatorName") or promo.get("influencerId") or ""),
                    "creator_username": str(promo.get("creatorUsername") or promo.get("creatorName") or ""),
                    "profile_url": promotion_report_url(promo),
                    "followers": followers_count,
                    "views": views_count,
                    "likes": likes_count,
                    "comments": comments_count,
                    "shares": shares_count,
                    "total_engagement": total_engagement_count,
                    "live_impressions": live_impressions,
                    "engagement_rate_by_followers": engagement_rate_by_followers,
                    "engagement_rate_by_views": engagement_rate_by_views,
                    "platform": platform,
                    "format": display_breakdown_format_name(promo.get("promoFormat")),
                }
            )

        total_views = sum(int(to_float(row["views"])) for row in influencer_performance)
        total_engagement = sum(int(row["total_engagement"]) for row in influencer_performance)
        total_followers = sum(to_float(row["followers"]) for row in influencer_performance)
        campaign_err = rate_percent(total_engagement, total_views)
        campaign_erf = rate_percent(total_engagement, total_followers)
        livestream_grouped: dict[tuple[str, str], dict[str, float]] = defaultdict(
            lambda: {"views": 0.0, "engagement": 0.0, "followers": 0.0}
        )
        for row in influencer_performance:
            grouped = livestream_grouped[(row["platform"], row["format"])]
            grouped["views"] += to_float(row["views"])
            grouped["engagement"] += to_float(row["total_engagement"])
            grouped["followers"] += to_float(row["followers"])
        for platform, formats in format_wise.items():
            for promo_format, metrics in formats.items():
                totals = livestream_grouped.get((platform, promo_format))
                if totals is None:
                    continue
                metrics["Total Reach"] = totals["views"]
                metrics["Total Engagement"] = totals["engagement"]
                metrics["Engagement Rate By Reach"] = rate_percent(
                    totals["engagement"], totals["views"]
                )
                metrics["Engagement Rate By Follower"] = rate_percent(
                    totals["engagement"], totals["followers"]
                )
                metrics["Cost Per Reach (CPR)"] = safe_divide(metrics["Budget"], totals["views"])
                metrics["Cost Per Engagement (CPE)"] = safe_divide(
                    metrics["Budget"], totals["engagement"]
                )

    return {
        "Campaign Overview": overview,
        "Campaign Performance": {
            "Total Reach": total_views,
            "Total Impact Score": total_impact,
            "Total Engagement": total_engagement,
            "Engagement Rate By Reach": campaign_err,
            "Engagement Rate By Follower": campaign_erf,
            "Cost Per Reach (CPR)": safe_divide(total_spend, total_views),
            "Cost Per Engagement (CPE)": safe_divide(total_spend, total_engagement),
            "Amount Spent": total_spend,
            "Total Live Impressions": total_live_impressions,
            "Total GMV": total_gmv,
            "Total Items Sold": total_items_sold,
            "Total SKU Orders": total_sku_orders,
        },
        "Influencers-wise Performance": influencer_performance if influencer_performance else influencer_rows,
        "Format-wise Performance": format_wise,
        "Post-type Performance": post_type_performance,
        "TikTok Influencer GMV Sales & Customer Demographics": livestream_demographics,
        "Source Checks": {
            "rawPromotionCount": len(promotions),
            "statsPromotionCount": len(latest_stats),
            "rawTotalReach": total_views,
            "rawTotalEngagement": total_engagement,
            "promotionTypes": sorted(promotion_types),
            "refundRecordCount": len(refund_rows),
            "refundUsdAmount": refund_usd_amount,
            "refundLocalAmount": refund_local_amount,
            "originalCampaignBudget": original_campaign_budget,
            "adjustedCampaignBudget": campaign_budget,
            "calculatedSpendBeforeReconciliation": calculated_spend,
            "spendReconciliationTarget": reconciliation_target,
            "spendReconciliationDifference": total_spend - reconciliation_target,
        },
    }


def spend_from_earnings(earnings: float, campaign_fee: float, conversion_rate: float) -> float:
    return earnings / (1 - campaign_fee) / conversion_rate


def safe_divide(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def rate_percent(numerator: float, denominator: float) -> float:
    """ERR/ERF as (engagement / views or followers) × 100."""
    return round(safe_divide(numerator, denominator) * 100, 2)


def promotion_report_url(promotion: dict[str, Any]) -> str:
    """Return the content or connected-account URL required by the report type."""
    promo_format = str(
        promotion.get("promoFormat") or promotion.get("format") or ""
    ).strip().casefold().replace("_", "-").replace(" ", "-")
    platform = str(
        promotion.get("promoPlatform") or promotion.get("platform") or ""
    ).strip().casefold()
    use_connected_account = promo_format in {
        "story",
        "stories",
    } or (platform == "tiktok" and promo_format in {"livestream", "live-stream", "live"})

    if use_connected_account:
        return str(
            promotion.get("connectedAccountLink")
            or promotion.get("connected_account_link")
            or promotion.get("profileUrl")
            or promotion.get("profile_url")
            or ""
        )
    return str(
        promotion.get("jobUrl")
        or promotion.get("job_url")
        or promotion.get("postUrl")
        or ""
    )


def promotion_creator_label(promotion: dict[str, Any]) -> str:
    return str(
        promotion.get("connectedAccountUserHandle")
        or promotion.get("creatorUsername")
        or promotion.get("creatorName")
        or promotion.get("influencerId")
        or ""
    )


def average(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def join_display(values: list[str]) -> str:
    values = [str(value).strip() for value in values if str(value).strip()]
    if len(values) <= 1:
        return "".join(values)
    if len(values) == 2:
        return " & ".join(values)
    return f"{', '.join(values[:-1])} & {values[-1]}"


def display_platform_name(value: Any) -> str:
    names = {
        "instagram": "Instagram",
        "tiktok": "TikTok",
        "youtube": "YouTube",
        "facebook": "Facebook",
        "twitch": "Twitch",
    }
    text = str(value or "").strip()
    key = text.casefold().replace(" ", "")
    return names.get(key, text.title())


def display_promo_format_name(value: Any) -> str:
    text = str(value or "").strip()
    key = text.casefold().replace("_", "-").replace(" ", "-")
    names = {
        "video": "Video",
        "videos": "Video",
        "reel": "Reel",
        "reels": "Reel",
        "image": "Image",
        "images": "Image",
        "carousel": "Carousel",
        "carousels": "Carousel",
        "livestream": "Livestream",
        "live-stream": "Livestream",
        "live": "Livestream",
        "story": "Story",
        "stories": "Story",
        "checkin": "Checkin",
        "check-in": "Checkin",
        "checkins": "Checkin",
        "check-ins": "Checkin",
        "short": "Short",
        "shorts": "Short",
    }
    return names.get(key, text.title())


def display_breakdown_format_name(value: Any) -> str:
    """Proper-case a format while preserving singular/plural breakdown labels."""
    text = str(value or "").strip()
    key = text.casefold().replace("_", "-").replace(" ", "-")
    plural_names = {
        "videos": "Videos",
        "reels": "Reels",
        "images": "Images",
        "carousels": "Carousels",
        "stories": "Stories",
        "checkins": "Checkins",
        "check-ins": "Checkins",
        "shorts": "Shorts",
    }
    return plural_names.get(key, display_promo_format_name(value))


def _normalize_promotion_type(value: Any) -> str:
    text = str(value or "").strip().lower().replace("_", "-").replace(" ", "-")
    if text in {"crosspost", "cross-posted", "cross-post"}:
        return "cross-post"
    if text in {"subpost", "sub-post", "sub"}:
        return "sub"
    return text


def classify_campaign_type(
    campaign: dict[str, Any], promotions: list[dict[str, Any]]
) -> str:
    """Classify the report branch from campaign and promotion documents."""
    if any(
        str(promo.get("promoPlatform", "")).strip().lower() == "tiktok"
        and str(promo.get("promoFormat", "")).strip().lower() == "livestream"
        for promo in promotions
    ):
        return "TikTok Livestream"

    promotion_types = {
        _normalize_promotion_type(promo.get("type"))
        for promo in promotions
        if _normalize_promotion_type(promo.get("type"))
    }
    is_single_or_legacy = not promotion_types or promotion_types == {"single"}
    has_single_parent = "single" in promotion_types
    if has_single_parent or is_single_or_legacy:
        if campaign.get("isBoostingOpted") is True:
            return "Organic Campaign"
        return "Standard"
    if {"cross-post", "sub"}.issubset(promotion_types):
        return "Cross-Posted & Sub post Campaign"
    return "Standard"


def filter_promotions_by_status(
    promotions: list[dict[str, Any]], promotion_statuses: tuple[str, ...]
) -> list[dict[str, Any]]:
    """Return only promotions whose status is configured as report-eligible."""
    eligible = {str(status).strip().casefold() for status in promotion_statuses}
    return [
        promotion
        for promotion in promotions
        if str(promotion.get("status") or "").strip().casefold() in eligible
    ]
