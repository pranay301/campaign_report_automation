from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

PLATFORM_DISPLAY_NAMES = {
    "instagram": "Instagram",
    "tiktok": "TikTok",
    "youtube": "YouTube",
    "facebook": "Facebook",
    "twitch": "Twitch",
}


OUT_OF_PLATFORM_FIELDS = (
    "campaign_reference",
    "promo_format",
    "promotion_type",
    "earnings",
    "job_title",
    "job_url",
    "followers",
    "views",
    "engagement",
    "engagement_rate_by_followers",
    "engagement_rate_by_views",
)


def _generated_out_of_platform_id(prefix: str, *values: Any) -> str:
    source = "|".join(str(value or "").strip().casefold() for value in values)
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}-{digest}"


def infer_platform_from_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = urlparse(text if "://" in text else f"https://{text}")
    hostname = str(parsed.hostname or "").casefold()
    domain_platforms = (
        (("instagram.com",), "Instagram"),
        (("tiktok.com",), "TikTok"),
        (("youtube.com", "youtu.be"), "YouTube"),
        (("facebook.com", "fb.watch"), "Facebook"),
        (("twitch.tv",), "Twitch"),
    )
    for domains, platform in domain_platforms:
        if any(hostname == domain or hostname.endswith(f".{domain}") for domain in domains):
            return platform
    return ""


def creator_identifier_from_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = urlparse(text if "://" in text else f"https://{text}")
    platform = infer_platform_from_url(text)
    parts = [part for part in parsed.path.split("/") if part]
    if not parts:
        return ""

    first = parts[0].strip()
    if platform == "TikTok" and first.startswith("@"):
        return f"tiktok:{first.casefold()}"
    if platform == "Instagram" and first.casefold() not in {
        "p",
        "reel",
        "reels",
        "stories",
        "tv",
    }:
        return f"instagram:{first.casefold()}"
    if platform == "YouTube":
        if first.startswith("@"):
            return f"youtube:{first.casefold()}"
        if first.casefold() in {"channel", "user", "c"} and len(parts) > 1:
            return f"youtube:{parts[1].casefold()}"
    if platform == "Facebook" and first.casefold() not in {
        "watch",
        "reel",
        "share",
        "photo",
        "permalink.php",
    }:
        return f"facebook:{first.casefold()}"
    if platform == "Twitch":
        return f"twitch:{first.casefold()}"
    return ""


def _pick_first(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            value = mapping[key]
            if isinstance(value, str) and not value.strip():
                continue
            return value
    return None


def canonical_platform_name(value: Any) -> str:
    """Return the report platform label, independent of source casing."""
    text = str(value or "").strip()
    if not text:
        return ""
    key = text.casefold().replace(" ", "")
    return PLATFORM_DISPLAY_NAMES.get(key, text.title())


def _normalize_platform(value: Any) -> str:
    return canonical_platform_name(value)


def _follower_index_key(influencer_id: Any, platform: Any) -> tuple[str, str]:
    return (str(influencer_id), canonical_platform_name(platform))


def _influencer_id_query_values(influencer_id: Any) -> list[Any]:
    values: list[Any] = [influencer_id]
    text = str(influencer_id)
    if influencer_id != text:
        values.append(text)
    try:
        from bson import ObjectId

        object_id = ObjectId(text)
        if object_id not in values:
            values.append(object_id)
    except Exception:
        pass
    unique: list[Any] = []
    seen: set[tuple[type, str]] = set()
    for value in values:
        marker = (type(value), str(value))
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(value)
    return unique


def resolve_requested_followers(
    stored_rows: list[tuple[Any, Any, int, str]],
    requested_pairs: list[tuple[Any, str]],
) -> dict[tuple[Any, str], int]:
    """Attach latest follower counts to the caller-provided (id, platform) pairs."""
    latest: dict[tuple[str, str], tuple[int, str]] = {}
    for influencer_id, platform, followers, collected_at in stored_rows:
        if influencer_id is None or not platform:
            continue
        key = _follower_index_key(influencer_id, platform)
        current = latest.get(key)
        collected = str(collected_at or "")
        if current is None or collected > current[1]:
            latest[key] = (int(followers or 0), collected)
    result: dict[tuple[Any, str], int] = {}
    for pair in dict.fromkeys(requested_pairs):
        influencer_id, platform = pair
        if not influencer_id or not platform:
            continue
        match = latest.get(_follower_index_key(influencer_id, platform))
        if match is not None:
            result[pair] = match[0]
    return result


def _normalize_promo_format(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.lower() == "livestream":
        return "Livestream"
    return text


def _normalize_rate(value: Any) -> float:
    """Return a percentage whether the source stores 0.094 or 9.4."""
    try:
        numeric = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    if numeric != 0 and abs(numeric) <= 1:
        return numeric * 100
    return numeric


def load_google_sheet_rows(path: str | Path) -> list[dict[str, Any]]:
    sheet_path = Path(path)
    if not sheet_path.exists():
        return []

    if sheet_path.suffix.lower() in {".xlsx", ".xlsm"}:
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise RuntimeError("openpyxl is required to read the out-of-platform workbook.") from exc
        workbook = load_workbook(sheet_path, read_only=True, data_only=True)
        worksheet = (
            workbook["Out-of-Platform Data"]
            if "Out-of-Platform Data" in workbook.sheetnames
            else workbook.active
        )
        values = worksheet.iter_rows(values_only=True)
        headers = [str(value or "").strip() for value in next(values, ())]
        rows = [
            {headers[index]: value for index, value in enumerate(row) if headers[index]}
            for row in values
            if any(value is not None and str(value).strip() for value in row)
        ]
        workbook.close()
        return rows

    if sheet_path.suffix.lower() == ".json":
        payload = json.loads(sheet_path.read_text(encoding="utf-8-sig"))
        if isinstance(payload, list):
            return [dict(row) for row in payload]
        if isinstance(payload, dict):
            for key in ("rows", "data", "records", "values"):
                value = payload.get(key)
                if isinstance(value, list):
                    return [dict(row) for row in value]
        raise ValueError(f"Google Sheet JSON at {sheet_path} must contain a list of row objects.")

    with sheet_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [dict(row) for row in reader]


def find_tiktok_livestream_csv(project_root: str | Path | None = None) -> Path | None:
    root = Path(project_root) if project_root is not None else Path(__file__).resolve().parents[1]
    templates_dir = root / "templates"
    candidate_paths: list[Path] = [
        templates_dir / "tiktok_livestream_campaign_data.csv",
        templates_dir / "tiktok_livestream_campaign_data_source_format - tiktok_livestream_campaign_data.csv",
    ]
    if templates_dir.exists():
        for match in sorted(templates_dir.glob("*tiktok*livestream*.csv")):
            candidate_paths.append(match)
    for candidate in candidate_paths:
        if candidate.exists():
            return candidate
    return None


def normalize_google_sheet_rows(rows: list[dict[str, Any]], campaign_id: Any) -> tuple[list[dict[str, Any]], dict[Any, dict[str, Any]], dict[tuple[Any, str], int]]:
    campaign_value = str(campaign_id)
    promotions: list[dict[str, Any]] = []
    latest_stats: dict[Any, dict[str, Any]] = {}
    followers: dict[tuple[Any, str], int] = {}

    for row in rows:
        row_map = {str(key): value for key, value in row.items()}
        row_campaign = _pick_first(row_map, "campaignId", "campaign_id", "campaign_ref", "referenceNumber", "campaign_reference")
        row_reference = _pick_first(row_map, "campaign_reference", "campaignReference", "referenceNumber")

        if row_campaign is not None and str(row_campaign) == campaign_value:
            matched_campaign = row_campaign
        elif row_reference is not None and str(row_reference) == campaign_value:
            matched_campaign = row_reference
        else:
            continue

        job_url = _pick_first(row_map, "jobUrl", "job_url", "url", "postUrl", "profile_url")
        promo_format = _normalize_promo_format(_pick_first(row_map, "promoFormat", "promo_format", "format", "contentFormat", "content_type"))
        promotion_id = _pick_first(
            row_map,
            "promotionId",
            "promotion_id",
            "_id",
            "promotionID",
            "postId",
            "post_id",
        ) or _generated_out_of_platform_id(
            "out-of-platform-promotion",
            campaign_value,
            promo_format,
            job_url,
        )
        platform = _normalize_platform(
            _pick_first(row_map, "promoPlatform", "platform", "socialPlatform")
            or infer_platform_from_url(job_url)
        )
        if not platform:
            raise ValueError(
                "Could not infer an out-of-platform promotion's platform from "
                f"job_url {job_url!r}. Use an Instagram, TikTok, YouTube, "
                "Facebook, or Twitch content URL."
            )
        influencer_id = _pick_first(
            row_map,
            "influencerId",
            "influencer_id",
            "creatorId",
            "creator_id",
        ) or creator_identifier_from_url(job_url)
        if not influencer_id:
            influencer_id = _generated_out_of_platform_id(
                "out-of-platform-creator", campaign_value, job_url
            )
        followers_value = _pick_first(row_map, "followers", "followersCount", "followerCount")

        promo = {
            "_id": promotion_id,
            "campaignId": matched_campaign,
            "status": _pick_first(row_map, "status") or "Payment Success",
            "influencerId": influencer_id,
            "promoPlatform": platform,
            "promoFormat": promo_format,
            "type": _pick_first(row_map, "type", "promotion_type", "promotionType") or "single",
            "earnings": _pick_first(row_map, "earnings", "earningAmount", "campaign_budget") or 0,
            "jobTitle": _pick_first(row_map, "jobTitle", "job_title", "title", "creator_name"),
            "jobUrl": job_url,
            "connectedAccountLink": _pick_first(
                row_map,
                "connectedAccountLink",
                "connected_account_link",
                "profileUrl",
                "profile_url",
            ),
            "connectedAccountUserHandle": _pick_first(
                row_map,
                "connectedAccountUserHandle",
                "connected_account_user_handle",
                "creator_username",
                "creatorUsername",
                "username",
            ),
            "creatorName": _pick_first(row_map, "creator_name", "creatorName"),
            "creatorUsername": _pick_first(row_map, "creator_username", "creatorUsername", "username") or "",
            "profileUrl": _pick_first(row_map, "profile_url", "profileUrl", "url") or "",
            "country": _pick_first(row_map, "country", "Country") or "",
            "customer_age_group": _pick_first(row_map, "customer_age_group", "customerAgeGroup", "age_group") or "",
            "customer_gender": _pick_first(row_map, "customer_gender", "customerGender", "gender") or "",
            "followers": _pick_first(row_map, "followers", "followerCount") or 0,
            "live_impression": _pick_first(row_map, "live_impression", "liveImpression") or 0,
            "views": _pick_first(row_map, "views", "viewCount") or 0,
            "likes": _pick_first(row_map, "likes", "likeCount") or 0,
            "comments": _pick_first(row_map, "comments", "commentCount") or 0,
            "shares": _pick_first(row_map, "shares", "shareCount") or 0,
            "engagement_rate_by_follower": _normalize_rate(_pick_first(row_map, "engagement_rate_by_follower", "engagementRateByFollower", "engagementRateByFollowers", "erf")),
            "engagement_rate_by_views": _normalize_rate(_pick_first(row_map, "engagement_rate_by_views", "engagementRateByViews", "err")),
            "is_follower": _pick_first(row_map, "is_follower", "isFollower") or 0,
            "non_follower": _pick_first(row_map, "non_follower", "nonFollower") or 0,
            "items_sold": _pick_first(row_map, "items_sold", "itemsSold") or 0,
            "average_selling_price": _pick_first(row_map, "average_selling_price", "averageSellingPrice") or 0,
            "customer_order_count": _pick_first(row_map, "customer_order_count", "customerOrderCount") or 0,
            "total_gmv": _pick_first(row_map, "total_gmv", "totalGmv") or 0,
            "campaign_budget": _pick_first(row_map, "campaign_budget", "campaignBudget") or 0,
            "livestream_duration_hours": _pick_first(row_map, "livestream_duration_hours"),
        }
        promotions.append(promo)

        latest_stats[promotion_id] = {
            "promotionId": promotion_id,
            "views": _pick_first(row_map, "views", "reach") or 0,
            "engagement": _pick_first(row_map, "engagement", "totalEngagement") or 0,
            "engagementRateByFollowers": _normalize_rate(_pick_first(row_map, "engagementRateByFollowers", "engagementRateByFollower", "engagement_rate_by_followers", "engagement_rate_by_follower", "erf")),
            "engagementRateByViews": _normalize_rate(_pick_first(row_map, "engagementRateByViews", "engagement_rate_by_views", "err")),
            "promotionalImpactScore": _pick_first(row_map, "promotionalImpactScore", "promotional_impact_score", "impactScore") or 0,
            "collectedAt": _pick_first(row_map, "collectedAt", "collected_at", "capturedAt") or "",
        }

        if influencer_id and platform:
            followers[(influencer_id, platform)] = int(float(followers_value or 0))

    return promotions, latest_stats, followers


class DataSource(ABC):
    @abstractmethod
    def get_campaign(self, campaign_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def get_promotions(self, campaign_object_id: Any, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def get_latest_stats(self, campaign_object_id: Any, promotion_ids: list[Any]) -> dict[Any, dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def get_latest_followers(self, influencer_platform_pairs: list[tuple[Any, str]]) -> dict[tuple[Any, str], int]:
        raise NotImplementedError

    @abstractmethod
    def get_campaign_refunds(
        self, campaign_object_id: Any, campaign_reference_number: str
    ) -> list[dict[str, Any]]:
        raise NotImplementedError


class FixtureDataSource(DataSource):
    def __init__(self, fixture_path: str | Path):
        self.fixture_path = Path(fixture_path)
        self.data = json.loads(self.fixture_path.read_text())

    def get_campaign(self, campaign_id: str) -> dict[str, Any] | None:
        for campaign in self.data.get("campaigns", []):
            if campaign.get("referenceNumber") == campaign_id or str(campaign.get("_id")) == campaign_id:
                return campaign
        return None

    def get_promotions(self, campaign_object_id: Any, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
        return [
            promo
            for promo in self.data.get("promotions", [])
            if promo.get("campaignId") == campaign_object_id and promo.get("status") in statuses
        ]

    def get_latest_stats(self, campaign_object_id: Any, promotion_ids: list[Any]) -> dict[Any, dict[str, Any]]:
        latest: dict[Any, dict[str, Any]] = {}
        promotion_set = set(promotion_ids)
        for stat in self.data.get("promotional_stats", []):
            if stat.get("campaignId") != campaign_object_id or stat.get("promotionId") not in promotion_set:
                continue
            current = latest.get(stat["promotionId"])
            if current is None or str(stat.get("collectedAt", "")) > str(current.get("collectedAt", "")):
                latest[stat["promotionId"]] = stat
        return latest

    def get_latest_followers(self, influencer_platform_pairs: list[tuple[Any, str]]) -> dict[tuple[Any, str], int]:
        stored_rows = [
            (
                row.get("influencerId"),
                row.get("platform"),
                int(row.get("followers") or 0),
                str(row.get("collectedAt") or ""),
            )
            for row in self.data.get("influencer_followers", [])
        ]
        return resolve_requested_followers(stored_rows, influencer_platform_pairs)

    def get_campaign_refunds(
        self, campaign_object_id: Any, campaign_reference_number: str
    ) -> list[dict[str, Any]]:
        return [
            payment
            for payment in self.data.get("campaign_payments_history", [])
            if payment.get("payment_mode") == "refund"
            and (
                str(payment.get("campaignId")) == str(campaign_object_id)
                or str(payment.get("campaignReferenceNumber"))
                == str(campaign_reference_number)
            )
        ]


class MergedDataSource(DataSource):
    """Combine database/fixture records with out-of-platform spreadsheet rows."""

    def __init__(
        self,
        base_source: DataSource,
        rows: list[dict[str, Any]],
        campaign_reference: str,
        campaign_object_id: Any,
    ):
        self.base_source = base_source
        if not rows:
            raise ValueError("The out-of-platform spreadsheet has no promotion rows.")
        available_columns = set(rows[0])
        missing_columns = [field for field in OUT_OF_PLATFORM_FIELDS if field not in available_columns]
        if missing_columns:
            raise ValueError(
                "Out-of-platform spreadsheet is missing required column(s): "
                + ", ".join(missing_columns)
            )
        for row_number, row in enumerate(rows, start=2):
            missing_values = [
                field
                for field in OUT_OF_PLATFORM_FIELDS
                if row.get(field) is None or str(row.get(field)).strip() == ""
            ]
            if missing_values:
                raise ValueError(
                    f"Out-of-platform spreadsheet row {row_number} has blank required field(s): "
                    + ", ".join(missing_values)
                )
        promotions, stats, followers = normalize_google_sheet_rows(rows, campaign_reference)
        if not promotions:
            raise ValueError(
                "No out-of-platform rows matched campaign_reference "
                f"'{campaign_reference}'. Update the template and try again."
            )
        seen_creator_formats: set[tuple[str, str]] = set()
        for promotion in promotions:
            creator_format = (
                str(promotion.get("influencerId") or "").casefold(),
                str(promotion.get("promoFormat") or "").casefold(),
            )
            if creator_format in seen_creator_formats:
                raise ValueError(
                    "An out-of-platform influencer can submit only one job per "
                    f"format; duplicate detected for {promotion.get('promoFormat')!r}."
                )
            seen_creator_formats.add(creator_format)
            promotion["campaignId"] = campaign_object_id
        self.sheet_promotions = promotions
        self.sheet_stats = stats
        self.sheet_followers = followers

    def get_campaign(self, campaign_id: str) -> dict[str, Any] | None:
        return self.base_source.get_campaign(campaign_id)

    def get_promotions(self, campaign_object_id: Any, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
        database_rows = self.base_source.get_promotions(campaign_object_id, statuses)
        return [*database_rows, *self.sheet_promotions]

    def get_latest_stats(self, campaign_object_id: Any, promotion_ids: list[Any]) -> dict[Any, dict[str, Any]]:
        sheet_ids = set(self.sheet_stats)
        database_ids = [promotion_id for promotion_id in promotion_ids if promotion_id not in sheet_ids]
        combined = self.base_source.get_latest_stats(campaign_object_id, database_ids)
        combined.update(
            {
                promotion_id: stat
                for promotion_id, stat in self.sheet_stats.items()
                if promotion_id in promotion_ids
            }
        )
        return combined

    def get_latest_followers(self, influencer_platform_pairs: list[tuple[Any, str]]) -> dict[tuple[Any, str], int]:
        requested = list(dict.fromkeys(influencer_platform_pairs))
        sheet_index = {
            _follower_index_key(influencer_id, platform): count
            for (influencer_id, platform), count in self.sheet_followers.items()
        }
        combined: dict[tuple[Any, str], int] = {}
        database_pairs: list[tuple[Any, str]] = []
        for pair in requested:
            match = sheet_index.get(_follower_index_key(*pair))
            if match is not None:
                combined[pair] = match
            else:
                database_pairs.append(pair)
        if database_pairs:
            combined.update(self.base_source.get_latest_followers(database_pairs))
        return combined

    def get_campaign_refunds(
        self, campaign_object_id: Any, campaign_reference_number: str
    ) -> list[dict[str, Any]]:
        return self.base_source.get_campaign_refunds(
            campaign_object_id, campaign_reference_number
        )

    def is_tiktok_livestream_campaign(self, campaign_object_id: Any) -> bool:
        detector = getattr(self.base_source, "is_tiktok_livestream_campaign", None)
        return bool(detector(campaign_object_id)) if callable(detector) else False


class MongoDataSource(DataSource):
    def __init__(self, mongo_uri: str | None = None, db_name: str | None = None):
        mongo_uri = mongo_uri or os.environ.get("CAMPAIGN_MONGO_URI")
        db_name = db_name or os.environ.get("CAMPAIGN_MONGO_DB")
        if not mongo_uri or not db_name:
            raise ValueError("Set CAMPAIGN_MONGO_URI and CAMPAIGN_MONGO_DB, or pass --mongo-uri and --mongo-db.")
        try:
            from pymongo import MongoClient
        except ImportError as exc:
            raise RuntimeError("pymongo is required for MongoDB mode. Install dependencies from requirements.txt.") from exc

        self.client = MongoClient(mongo_uri)
        self.db = self.client[db_name]
        self.campaigns_col = self.db["campaigns"]
        self.promotions_col = self.db["promotions"]
        self.promo_sets_col = self.db["promo_sets"]
        self.promotional_stats_col = self.db["promotional_stats"]
        self.followers_col = self.db["influencer_followers"]
        self.campaign_payments_history_col = self.db["campaign_payments_history"]
        # A data-source instance is scoped to one report run. Cache immutable query
        # results so report-type detection and metric construction do not repeat
        # identical database reads.
        self._campaign_cache: dict[str, dict[str, Any] | None] = {}
        self._promotions_cache: dict[tuple[str, tuple[str, ...]], list[dict[str, Any]]] = {}
        self._livestream_promo_set_cache: dict[str, dict[str, Any] | None] = {}
        self._livestream_sheet_cache: dict[
            str,
            tuple[
                list[dict[str, Any]],
                dict[Any, dict[str, Any]],
                dict[tuple[Any, str], int],
            ]
            | None,
        ] = {}

    def _find_tiktok_livestream_promo_set(self, campaign_object_id: Any) -> dict[str, Any] | None:
        if campaign_object_id is None:
            return None
        cache_key = str(campaign_object_id)
        if cache_key in self._livestream_promo_set_cache:
            return self._livestream_promo_set_cache[cache_key]

        lookup_values: list[Any] = [campaign_object_id, str(campaign_object_id)]
        try:
            from bson import ObjectId

            object_id = ObjectId(str(campaign_object_id))
            if object_id not in lookup_values:
                lookup_values.append(object_id)
        except Exception:
            pass

        result = self.promo_sets_col.find_one(
            {
                "$or": [{"campaignId": value} for value in lookup_values],
                "platform": {"$regex": "^tiktok$", "$options": "i"},
                "promoFormat": {"$regex": "^livestream$", "$options": "i"},
            }
        )
        self._livestream_promo_set_cache[cache_key] = result
        return result

    def is_tiktok_livestream_campaign(self, campaign_object_id: Any) -> bool:
        return self._find_tiktok_livestream_promo_set(campaign_object_id) is not None

    def _get_tiktok_livestream_sheet(self, campaign_object_id: Any) -> tuple[list[dict[str, Any]], dict[Any, dict[str, Any]], dict[tuple[Any, str], int]] | None:
        cache_key = str(campaign_object_id)
        if cache_key in self._livestream_sheet_cache:
            return self._livestream_sheet_cache[cache_key]
        promo_set = self._find_tiktok_livestream_promo_set(campaign_object_id)
        if promo_set is None:
            self._livestream_sheet_cache[cache_key] = None
            return None

        sheet_path = find_tiktok_livestream_csv(Path(__file__).resolve().parents[1])
        if sheet_path is None:
            self._livestream_sheet_cache[cache_key] = None
            return None

        rows = load_google_sheet_rows(sheet_path)
        if not rows:
            self._livestream_sheet_cache[cache_key] = None
            return None

        result = normalize_google_sheet_rows(rows, str(campaign_object_id))
        self._livestream_sheet_cache[cache_key] = result
        return result

    def get_campaign(self, campaign_id: str) -> dict[str, Any] | None:
        cache_key = str(campaign_id)
        if cache_key in self._campaign_cache:
            return self._campaign_cache[cache_key]
        try:
            from bson import ObjectId

            object_id = ObjectId(campaign_id)
        except Exception:
            object_id = None

        query = {"$or": [{"referenceNumber": campaign_id}, {"_id": campaign_id}]}
        if object_id is not None:
            query["$or"].append({"_id": object_id})
        result = self.campaigns_col.find_one(query)
        self._campaign_cache[cache_key] = result
        return result

    def get_promotions(self, campaign_object_id: Any, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
        cache_key = (str(campaign_object_id), tuple(statuses))
        if cache_key in self._promotions_cache:
            return self._promotions_cache[cache_key]
        special = self._get_tiktok_livestream_sheet(campaign_object_id)
        if special is not None:
            result = special[0]
        else:
            result = list(
                self.promotions_col.find(
                    {"campaignId": campaign_object_id, "status": {"$in": list(statuses)}}
                )
            )
        self._promotions_cache[cache_key] = result
        return result

    def get_latest_stats(self, campaign_object_id: Any, promotion_ids: list[Any]) -> dict[Any, dict[str, Any]]:
        special = self._get_tiktok_livestream_sheet(campaign_object_id)
        if special is not None:
            return special[1]
        promotion_ids = list(dict.fromkeys(promotion_ids))
        if not promotion_ids:
            return {}
        pipeline = [
            {"$match": {"campaignId": campaign_object_id, "promotionId": {"$in": promotion_ids}}},
            {"$sort": {"promotionId": 1, "collectedAt": -1}},
            {"$group": {"_id": "$promotionId", "latestDoc": {"$first": "$$ROOT"}}},
            {"$replaceRoot": {"newRoot": "$latestDoc"}},
        ]
        return {row["promotionId"]: row for row in self.promotional_stats_col.aggregate(pipeline)}

    def get_latest_followers(self, influencer_platform_pairs: list[tuple[Any, str]]) -> dict[tuple[Any, str], int]:
        influencer_platform_pairs = list(dict.fromkeys(influencer_platform_pairs))
        or_conditions = [
            {
                "influencerId": {"$in": _influencer_id_query_values(influencer_id)},
                "platform": {
                    "$regex": f"^{re.escape(str(platform).strip())}$",
                    "$options": "i",
                },
            }
            for influencer_id, platform in influencer_platform_pairs
            if influencer_id and platform
        ]
        if not or_conditions:
            return {}
        pipeline = [
            {"$match": {"$or": or_conditions}},
            {"$sort": {"influencerId": 1, "collectedAt": -1}},
            {
                "$group": {
                    "_id": {
                        "influencerId": {"$toString": "$influencerId"},
                        "platform": {"$toLower": "$platform"},
                    },
                    "latestDoc": {"$first": "$$ROOT"},
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "influencerId": "$latestDoc.influencerId",
                    "platform": "$latestDoc.platform",
                    "followers": "$latestDoc.followers",
                    "collectedAt": "$latestDoc.collectedAt",
                }
            },
        ]
        stored_rows = [
            (
                row.get("influencerId"),
                row.get("platform"),
                int(row.get("followers") or 0),
                str(row.get("collectedAt") or ""),
            )
            for row in self.followers_col.aggregate(pipeline)
        ]
        return resolve_requested_followers(stored_rows, influencer_platform_pairs)

    def get_campaign_refunds(
        self, campaign_object_id: Any, campaign_reference_number: str
    ) -> list[dict[str, Any]]:
        campaign_matches: list[dict[str, Any]] = [
            {
                "campaignId": {
                    "$in": _influencer_id_query_values(campaign_object_id)
                }
            }
        ]
        if campaign_reference_number:
            campaign_matches.append(
                {"campaignReferenceNumber": campaign_reference_number}
            )
        return list(
            self.campaign_payments_history_col.find(
                {
                    "payment_mode": "refund",
                    "$or": campaign_matches,
                }
            )
        )
