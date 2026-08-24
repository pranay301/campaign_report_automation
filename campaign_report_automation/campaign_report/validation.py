from __future__ import annotations

from datetime import date
from typing import Any


class ValidationError(Exception):
    """Raised when essential campaign data is missing or unsafe to report."""


def require_columns(rows: list[dict[str, Any]], required: set[str], label: str) -> None:
    for idx, row in enumerate(rows, start=1):
        normalized = set(row)
        alias_map = {
            "promoPlatform": {"promoPlatform", "platform"},
            "promoFormat": {"promoFormat", "format"},
            "campaignId": {"campaignId", "campaign_id"},
            "influencerId": {"influencerId", "influencer_id"},
            "promotionId": {"promotionId", "promotion_id"},
            "campaign_reference": {"campaign_reference", "campaignReference"},
        }
        missing = []
        for field in sorted(required):
            variants = alias_map.get(field, {field})
            if not any(v in normalized for v in variants):
                missing.append(field)
        if missing:
            raise ValidationError(f"{label} row {idx} is missing required field(s): {', '.join(missing)}")


def ensure_date_range(start_date: str | None, end_date: str | None) -> None:
    if not start_date or not end_date:
        return
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except ValueError as exc:
        raise ValidationError("Dates must use YYYY-MM-DD format.") from exc
    if start > end:
        raise ValidationError(f"Invalid date range: start date {start_date} is after end date {end_date}.")


def validate_campaign_inputs(
    campaign: dict[str, Any] | None,
    promotions: list[dict[str, Any]],
    latest_stats: dict[Any, dict[str, Any]],
    supported_platforms: tuple[str, ...],
    start_date: str | None = None,
    end_date: str | None = None,
    supported_formats: tuple[str, ...] | None = None,
) -> None:
    ensure_date_range(start_date, end_date)
    if campaign is None:
        raise ValidationError("Campaign not found.")
    promotion_types = {
        _normalize_promotion_type(promotion.get("type"))
        for promotion in promotions
        if _normalize_promotion_type(promotion.get("type"))
    }
    is_single_or_legacy = not promotion_types or "single" in promotion_types
    is_livestream = any(
        str(promotion.get("promoPlatform") or promotion.get("platform") or "").strip().lower()
        == "tiktok"
        and str(promotion.get("promoFormat") or promotion.get("format") or "").strip().lower()
        == "livestream"
        for promotion in promotions
    )
    if not is_livestream:
        if campaign.get("localCurrencyBudget") is None:
            raise ValidationError(
                "Campaign is missing the campaigns.localCurrencyBudget field."
            )
        if to_float(campaign.get("localCurrencyBudget")) < 0:
            raise ValidationError("Campaign localCurrencyBudget cannot be negative.")
    if campaign.get("isBoostingOpted") is True and is_single_or_legacy and not is_livestream:
        if not campaign.get("currencyCode"):
            raise ValidationError("Boosted campaign is missing the campaigns.currencyCode field.")
        boosting_details = campaign.get("boostingDetails")
        if not isinstance(boosting_details, dict) or boosting_details.get("localCurrencyBudget") is None:
            raise ValidationError(
                "Boosted campaign is missing boostingDetails.localCurrencyBudget."
            )
        total_budget = to_float(campaign.get("localCurrencyBudget"))
        boosting_budget = to_float(boosting_details.get("localCurrencyBudget"))
        if total_budget < 0 or boosting_budget < 0:
            raise ValidationError("Boosted campaign budgets cannot be negative.")
        if boosting_budget > total_budget:
            raise ValidationError(
                "boostingDetails.localCurrencyBudget cannot exceed the total campaign budget."
            )
    if not promotions:
        raise ValidationError("No eligible campaign promotions found for the configured statuses.")

    required_promo_fields = {"_id", "campaignId", "status", "influencerId"}
    if not any(
        str(p.get("promoPlatform") or p.get("platform") or "").lower() == "tiktok"
        and str(p.get("promoFormat") or p.get("format") or "").lower() == "livestream"
        for p in promotions
    ):
        required_promo_fields.add("earnings")
    require_columns(promotions, required_promo_fields | {"promoPlatform", "promoFormat"}, "promotion")
    require_columns(
        list(latest_stats.values()),
        {"promotionId", "views", "engagement", "engagementRateByFollowers", "engagementRateByViews"},
        "promotional_stats",
    )

    seen: set[Any] = set()
    duplicates: set[Any] = set()
    for promo in promotions:
        promo_id = promo["_id"]
        if promo_id in seen:
            duplicates.add(promo_id)
        seen.add(promo_id)
    if duplicates:
        raise ValidationError(f"Duplicate promotion records found: {sorted(map(str, duplicates))}")

    missing_stats = sorted(str(promo["_id"]) for promo in promotions if promo["_id"] not in latest_stats)
    if missing_stats:
        raise ValidationError(f"Missing latest promotional stats for promotion(s): {', '.join(missing_stats)}")

    supported = {p.lower() for p in supported_platforms}
    unsupported = sorted({str(p.get("promoPlatform")) for p in promotions if str(p.get("promoPlatform", "")).lower() not in supported})
    if unsupported:
        raise ValidationError(f"Unsupported platform(s): {', '.join(unsupported)}")

    if supported_formats:
        supported_format_names = {
            _normalize_content_format(value) for value in supported_formats
        }
        unsupported_formats = sorted(
            {
                str(promotion.get("promoFormat"))
                for promotion in promotions
                if _normalize_content_format(promotion.get("promoFormat"))
                not in supported_format_names
            }
        )
        if unsupported_formats:
            raise ValidationError(
                f"Unsupported content format(s): {', '.join(unsupported_formats)}"
            )

    campaign_fee = to_float(campaign.get("campaignAtisfyFee", 0))
    conversion_rate = to_float(campaign.get("currencyConversionRate", 1))
    if campaign_fee >= 1:
        raise ValidationError("campaignAtisfyFee must be below 1.0 so spend can be calculated.")
    if conversion_rate <= 0:
        raise ValidationError("currencyConversionRate must be greater than zero.")

    for promo in promotions:
        if not (
            str(promo.get("promoPlatform", "")).lower() == "tiktok"
            and str(promo.get("promoFormat", "")).lower() == "livestream"
        ):
            validate_non_negative_number(promo.get("earnings"), f"earnings for promotion {promo.get('_id')}")
        if not promo.get("promoPlatform") or not promo.get("promoFormat"):
            raise ValidationError(f"Promotion {promo.get('_id')} has missing platform or content format.")

    for promo_id, stat in latest_stats.items():
        for field in ("views", "engagement", "engagementRateByFollowers", "engagementRateByViews"):
            validate_non_negative_number(stat.get(field), f"{field} for promotion {promo_id}")

    total_views = sum(to_float(stat.get("views")) for stat in latest_stats.values())
    total_engagement = sum(to_float(stat.get("engagement")) for stat in latest_stats.values())
    if total_views <= 0:
        raise ValidationError("Total reach/views is zero; report would be misleading.")
    if total_engagement <= 0:
        raise ValidationError("Total engagement is zero; CPE and engagement-rate reporting would be misleading.")


def validate_non_negative_number(value: Any, label: str) -> None:
    number = to_float(value)
    if number < 0:
        raise ValidationError(f"Invalid negative value for {label}: {value}")


def to_float(value: Any, default: float = 0.0) -> float:
    if is_missing_numeric(value):
        return default
    if hasattr(value, "to_decimal"):
        value = value.to_decimal()
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"Malformed numeric value: {value!r}")


def is_missing_numeric(value: Any) -> bool:
    if value is None:
        return True
    if not isinstance(value, str):
        return False
    return value.strip().lower() in {"", "n/a", "na", "not available", "-", "--"}


def _normalize_promotion_type(value: Any) -> str:
    text = str(value or "").strip().lower().replace("_", "-").replace(" ", "-")
    if text in {"crosspost", "cross-posted", "cross-post"}:
        return "cross-post"
    if text in {"subpost", "sub-post", "sub"}:
        return "sub"
    return text


def _normalize_content_format(value: Any) -> str:
    text = str(value or "").strip().lower().replace("_", "-").replace(" ", "-")
    aliases = {
        "videos": "video",
        "reels": "reel",
        "images": "image",
        "carousels": "carousel",
        "live-stream": "livestream",
        "live": "livestream",
        "stories": "story",
        "shorts": "short",
        "check-in": "checkin",
        "check-ins": "checkin",
        "checkins": "checkin",
    }
    return aliases.get(text, text)
