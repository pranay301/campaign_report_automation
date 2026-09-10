from __future__ import annotations

import argparse
import csv
import math
import re
import sys
import time
from pathlib import Path
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import openpyxl

from campaign_report.config import DEFAULT_REPORTS_DIR, load_config
from campaign_report.data_sources import DataSource, normalize_google_sheet_rows
from campaign_report.environment import load_dotenv
from campaign_report.formatting import slugify
from campaign_report.metrics import build_report_data
from campaign_report.report_docx import generate_docx

ROOT = Path(__file__).resolve().parent
LIVESTREAM_WORKBOOK_FILENAME = "tiktok_livestream_campaign_data_source_format.xlsx"


def numeric_cell(value: object, field: str, default: float = 0.0) -> float:
    """Convert numeric cells after narrowing openpyxl's possible value types."""
    if value is None or value == "":
        return default
    if isinstance(value, (int, float, Decimal, str)):
        try:
            number = float(value)
            if isinstance(value, bool) or not math.isfinite(number) or number < 0:
                raise ValueError("Expected a finite non-negative number")
            return number
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"{field} must contain a number; got {value!r}.") from exc
    raise ValueError(f"{field} must contain a number; got {type(value).__name__}.")


def find_tiktok_livestream_excel(project_root: str | Path | None = None) -> Path | None:
    """Use only the workbook maintained for future livestream campaigns."""
    root = Path(project_root) if project_root is not None else ROOT
    path = root / "templates" / LIVESTREAM_WORKBOOK_FILENAME
    return path if path.is_file() else None



class LivestreamExcelSource(DataSource):
    def __init__(
        self,
        excel_path: Path,
        campaign: dict[str, Any] | None = None,
        campaign_reference: str = "LIVE-01",
    ):
        self.excel_path = excel_path
        self.campaign = dict(campaign or {})
        self.campaign_reference = campaign_reference
        # Load with data_only=True to get calculated values instead of formulas
        self.wb = openpyxl.load_workbook(excel_path, data_only=True)
        try:
            self.metadata = self._load_metadata()
            self.total_budget = self._load_total_budget()
            self.rows = self._load_data_rows()
        finally:
            self.wb.close()

    def _load_metadata(self) -> dict[str, Any]:
        if "campaign_budget" not in self.wb.sheetnames:
            return {}
        sheet = self.wb["campaign_budget"]
        return {
            str(cell.value).strip().lower(): sheet.cell(2, cell.column).value
            for cell in sheet[1] if cell.value is not None
        }

    def _load_total_budget(self) -> float:
        """Load total campaign budget from campaign_budget sheet."""
        fallback = self.campaign.get("budget")
        fallback = 5000.0 if fallback is None else float(fallback)
        if "campaign_budget" not in self.wb.sheetnames:
            return fallback
        ws = self.wb["campaign_budget"]
        budget_value = self.metadata.get("campaign_budget", ws["A2"].value)
        return numeric_cell(budget_value, "campaign_budget!A2", fallback)

    def _load_data_rows(self) -> list[dict[str, Any]]:
        """Load data rows from data sheet."""
        if "data" not in self.wb.sheetnames:
            raise ValueError("Livestream workbook must contain a data sheet.")
        ws = self.wb["data"]
        headers = [str(cell.value).strip() if cell.value is not None else "" for cell in ws[1]]
        rows: list[dict[str, Any]] = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if all(value is None for value in row):  # Skip empty rows
                continue
            row_dict: dict[str, Any] = {header: value for header, value in zip(headers, row) if header}
            for field in ("campaign_id", "campaign_reference", "promotionId", "influencerId", "status", "platform", "promoFormat"):
                if row_dict.get(field) is not None:
                    row_dict[field] = str(row_dict[field]).strip()
            for field in ("followers", "live_impression", "views", "likes", "comments", "shares",
                          "items_sold", "average_selling_price", "customer_order_count", "total_gmv",
                          "is_follower", "non_follower", "livestream_duration_hours"):
                if row_dict.get(field) not in (None, ""):
                    row_dict[field] = numeric_cell(row_dict[field], field)
                    if field in ("followers", "live_impression", "views", "likes", "comments", "shares", "items_sold", "customer_order_count") and not row_dict[field].is_integer():
                        raise ValueError(f"{field} must be a whole-number count.")
            
            # Compute engagement rates if they're formulas (None or string)
            # engagement = likes + comments + shares
            likes = numeric_cell(row_dict.get("likes"), "likes")
            comments = numeric_cell(row_dict.get("comments"), "comments")
            shares = numeric_cell(row_dict.get("shares"), "shares")
            engagement = likes + comments + shares
            
            # engagement_rate_by_follower = (engagement / followers) * 100
            followers = numeric_cell(row_dict.get("followers"), "followers")
            engagement_rate_by_follower = (engagement / followers * 100) if followers else 0
            
            # engagement_rate_by_views = (engagement / views) * 100
            views = numeric_cell(row_dict.get("views"), "views")
            engagement_rate_by_views = (engagement / views * 100) if views else 0
            
            # Recompute formula-backed fields. Excel commonly caches these formulas
            # as decimals (0.094) while the report expects percentages (9.4).
            row_dict["engagement"] = engagement
            row_dict["engagement_rate_by_follower"] = engagement_rate_by_follower
            row_dict["engagement_rate_by_views"] = engagement_rate_by_views
            
            rows.append(row_dict)
        return rows

    def get_campaign(self, campaign_id: str) -> dict[str, Any]:
        supplied_name = bool(self.campaign.get("name"))
        supplied_goal = bool((self.campaign.get("goal") or {}).get("type"))
        supplied_currency = bool(self.campaign.get("currencyCode"))
        campaign = dict(self.campaign)
        campaign.setdefault("_id", "cmp_live_01")
        campaign.setdefault("referenceNumber", campaign_id)
        campaign.setdefault("name", "TikTok Livestream Campaign")
        campaign.setdefault("goal", {"type": "Conversion"})
        campaign["budget"] = self.total_budget
        campaign.setdefault("currencyCode", "SGD")
        campaign.setdefault("currencyConversionRate", 1)
        campaign.setdefault("campaignAtisfyFee", 0)
        matching_rows = [row for row in self.rows if str(row.get("campaign_reference") or row.get("campaign_id") or "").strip() == self.campaign_reference]
        goals = {str(row["campaign_goal"]).strip() for row in matching_rows if row.get("campaign_goal")}
        if len(goals) > 1:
            raise ValueError("campaign_goal must agree across the campaign's promotion rows.")
        if goals and not supplied_goal:
            campaign["goal"] = {"type": next(iter(goals))}
        metadata = getattr(self, "metadata", {})
        if metadata.get("campaign_name") and not supplied_name:
            campaign["name"] = str(metadata["campaign_name"]).strip()
        currency = metadata.get("currency_code")
        if currency and not supplied_currency:
            currency = str(currency).strip().upper()
            if not re.fullmatch(r"[A-Z]{3}", currency):
                raise ValueError("currency_code must be a three-letter code such as SGD.")
            campaign["currencyCode"] = currency
        for field, target in (("start_date", "startDate"), ("end_date", "endDate")):
            value = metadata.get(field)
            if value:
                if isinstance(value, datetime):
                    value = value.date()
                campaign[target] = (value if isinstance(value, date) else date.fromisoformat(str(value))).isoformat()
        if campaign.get("startDate") and campaign.get("endDate") and str(campaign["startDate"]) > str(campaign["endDate"]):
            raise ValueError("Campaign start_date cannot be after end_date.")
        return campaign

    def get_promotions(self, campaign_object_id: Any, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
        eligible_statuses = {str(status).strip().casefold() for status in statuses}
        matching_rows = [
            row for row in self.rows
            if str(row.get("campaign_reference") or row.get("campaign_id") or "").strip()
            == self.campaign_reference
            and str(row.get("status") or "Payment Success").strip().casefold()
            in eligible_statuses
        ]
        supplied_titles = [
            str(row.get("job_title") or row.get("jobTitle") or "").strip()
            for row in matching_rows
            if str(row.get("job_title") or row.get("jobTitle") or "").strip()
        ]
        if matching_rows and not supplied_titles:
            raise ValueError(
                "At least one job_title description is required for each TikTok livestream "
                "campaign so the Why Performed Well section can be generated."
            )
        promotions, _, _ = normalize_google_sheet_rows(self.rows, self.campaign_reference)
        titles_by_promotion = {
            str(row.get("promotionId") or row.get("promotion_id") or ""): str(
                row.get("job_title") or row.get("jobTitle") or ""
            ).strip()
            for row in matching_rows
        }
        for promo in promotions:
            promo["campaignId"] = campaign_object_id
            promo.setdefault("status", "Payment Success")
            # Never use a creator name as creative evidence. A single populated
            # job_title may describe the whole livestream campaign.
            promo["jobTitle"] = titles_by_promotion.get(str(promo.get("_id"))) or None
        return [
            promo
            for promo in promotions
            if str(promo.get("status") or "").strip().casefold() in eligible_statuses
        ]

    def get_latest_stats(self, campaign_object_id: Any, promotion_ids: list[Any]) -> dict[Any, dict[str, Any]]:
        _, latest_stats, _ = normalize_google_sheet_rows(self.rows, self.campaign_reference)
        eligible_ids = set(promotion_ids)
        return {
            key: {
                **value,
                "engagementRateByFollowers": value.get("engagementRateByFollowers", 0),
                "engagementRateByViews": value.get("engagementRateByViews", 0),
            }
            for key, value in latest_stats.items()
            if key in eligible_ids
        }

    def get_latest_followers(self, influencer_platform_pairs: list[tuple[Any, str]]) -> dict[tuple[Any, str], int]:
        _, _, followers = normalize_google_sheet_rows(self.rows, self.campaign_reference)
        return followers

    def get_campaign_refunds(
        self, campaign_object_id: Any, campaign_reference_number: str
    ) -> list[dict[str, Any]]:
        """Livestream spreadsheet inputs do not contain payment refund records."""
        return []

class LivestreamCsvSource(LivestreamExcelSource):
    """Use the same campaign and filtering behavior for CSV and Excel inputs."""

    def __init__(
        self,
        csv_path: Path,
        campaign: dict[str, Any] | None = None,
        campaign_reference: str = "LIVE-01",
    ):
        self.csv_path = csv_path
        self.campaign = dict(campaign or {})
        self.campaign_reference = campaign_reference
        budget = self.campaign.get("budget")
        self.total_budget = 5000.0 if budget is None else float(budget)
        with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            self.rows = list(csv.DictReader(csv_file))


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a TikTok livestream report.")
    parser.add_argument("output", nargs="?", help="Optional output DOCX path.")
    parser.add_argument("--campaign-id", default="LIVE-01", help="Campaign reference in the data sheet.")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    # Use the maintained workbook; never silently substitute an old CSV.
    excel_path = find_tiktok_livestream_excel(ROOT)
    
    if excel_path:
        print("[INFO] Loading data from Excel file...")
        print(f"       File: {excel_path.name}")
        data_source = LivestreamExcelSource(excel_path, campaign_reference=args.campaign_id)
        total_budget = data_source.total_budget
        print(f"       Total Campaign Budget: SGD {total_budget:,.2f}")
    else:
        print(f"[ERROR] Livestream workbook not found: {ROOT / 'templates' / LIVESTREAM_WORKBOOK_FILENAME}")
        return 2

    config = load_config(ROOT / "config" / "report_config.json")
    report_data = build_report_data(data_source, args.campaign_id, config)

    output_dir = DEFAULT_REPORTS_DIR
    
    # Check for custom output path from command line
    if args.output:
        out_path = Path(args.output)
    else:
        campaign_reference = slugify(str(data_source.campaign_reference)).upper()
        campaign_type = slugify(str(report_data["Campaign Overview"].get("Campaign Type") or "TikTok Livestream"))
        campaign_name = slugify(str(report_data["Campaign Overview"].get("Name") or "LIVE-01"))
        generated_at = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        out_path = output_dir / f"({campaign_reference})_({campaign_type})_{campaign_name}_{generated_at}.docx"
    
    # Ensure output directory exists
    out_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Primary output path (fall back to a unique file if the requested path is locked)
    success_path = None
    strategies = [
        ("Primary location", out_path),
        ("Timestamped location", out_path.parent / f"{out_path.stem}-{datetime.now().strftime('%H%M%S')}.docx"),
    ]
    
    for strategy_idx, (strategy_name, strategy_path) in enumerate(strategies):
        try:
            print(f"[ATTEMPT {strategy_idx + 1}] Trying {strategy_name}...")
            
            generate_docx(
                report_data,
                config,
                strategy_path,
                template_path=ROOT / "templates" / "tiktok_livestream_campaign _templete.docx",
                require_ai_narratives=True,
            )
            success_path = strategy_path
            print("[OK] Report generated successfully!")
            print(f"     Location: {strategy_name}")
            break
        except PermissionError as pe:
            print(f"[WARNING] {strategy_name} is locked, trying next strategy...")
            print(f"          Error: {pe}")
            time.sleep(0.5)  # Brief delay before retrying
            continue
        except Exception as e:
            print(f"[ERROR] {strategy_name} failed: {e}")
            break
    
    if success_path and success_path.exists():
        print("\n[REPORT] Report Details:")
        print(f"         Path: {success_path.resolve()}")
        print(f"         Size: {success_path.stat().st_size} bytes")
        print(f"         Modified: {datetime.fromtimestamp(success_path.stat().st_mtime)}")
        return 0
    else:
        print("[ERROR] Failed to generate report on any available path")
        return 1


if __name__ == "__main__":
    sys.exit(main())
