from __future__ import annotations

import csv
import os
import sys
import time
from pathlib import Path
from datetime import datetime
from typing import Any

import openpyxl

from campaign_report.config import DEFAULT_REPORTS_DIR, load_config
from campaign_report.data_sources import find_tiktok_livestream_csv, normalize_google_sheet_rows
from campaign_report.environment import load_dotenv
from campaign_report.formatting import slugify
from campaign_report.metrics import build_report_data
from campaign_report.report_docx import generate_docx

ROOT = Path(__file__).resolve().parent


def find_tiktok_livestream_excel(project_root: str | Path | None = None) -> Path | None:
    """Find the TikTok livestream Excel file."""
    root = Path(project_root) if project_root is not None else Path(__file__).resolve().parents[1]
    templates_dir = root / "templates"
    candidate_paths: list[Path] = [
        templates_dir / "tiktok_livestream_campaign_data_source_format - tiktok_livestream_campaign_data.xlsx",
    ]
    if templates_dir.exists():
        for match in sorted(templates_dir.glob("*tiktok*livestream*.xlsx")):
            candidate_paths.append(match)
    for candidate in candidate_paths:
        if candidate.exists():
            return candidate
    return None


class LivestreamExcelSource:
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
        self.total_budget = self._load_total_budget()
        self.rows = self._load_data_rows()

    def _load_total_budget(self) -> float:
        """Load total campaign budget from campaign_budget sheet."""
        if "campaign_budget" not in self.wb.sheetnames:
            return float(self.campaign.get("budget") or 5000.0)
        ws = self.wb["campaign_budget"]
        budget_value = ws["A2"].value
        return float(budget_value) if budget_value else float(self.campaign.get("budget") or 5000.0)

    def _load_data_rows(self) -> list[dict[str, Any]]:
        """Load data rows from data sheet."""
        if "data" not in self.wb.sheetnames:
            return []
        ws = self.wb["data"]
        headers = [cell.value for cell in ws[1]]
        rows = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if row[0] is None:  # Skip empty rows
                continue
            row_dict = dict(zip(headers, row))
            
            # Compute engagement rates if they're formulas (None or string)
            # engagement = likes + comments + shares
            likes = row_dict.get("likes") or 0
            comments = row_dict.get("comments") or 0
            shares = row_dict.get("shares") or 0
            engagement = likes + comments + shares
            
            # engagement_rate_by_follower = (engagement / followers) * 100
            followers = row_dict.get("followers") or 1
            engagement_rate_by_follower = (engagement / followers * 100) if followers else 0
            
            # engagement_rate_by_views = (engagement / views) * 100
            views = row_dict.get("views") or 1
            engagement_rate_by_views = (engagement / views * 100) if views else 0
            
            # Recompute formula-backed fields. Excel commonly caches these formulas
            # as decimals (0.094) while the report expects percentages (9.4).
            row_dict["engagement"] = engagement
            row_dict["engagement_rate_by_follower"] = engagement_rate_by_follower
            row_dict["engagement_rate_by_views"] = engagement_rate_by_views
            
            rows.append(row_dict)
        return rows

    def get_campaign(self, campaign_id: str):
        campaign = dict(self.campaign)
        campaign.setdefault("_id", "cmp_live_01")
        campaign.setdefault("referenceNumber", campaign_id)
        campaign.setdefault("name", "TikTok Livestream Campaign")
        campaign.setdefault("goal", {"type": "Conversion"})
        campaign["budget"] = self.total_budget
        campaign.setdefault("currencyCode", "SGD")
        campaign.setdefault("currencyConversionRate", 1)
        campaign.setdefault("campaignAtisfyFee", 0)
        return campaign

    def get_promotions(self, campaign_object_id, statuses):
        promotions, _, _ = normalize_google_sheet_rows(self.rows, self.campaign_reference)
        for promo in promotions:
            promo["campaignId"] = campaign_object_id
            promo.setdefault("status", "Payment Success")
            # Add customer demographic fields
            promo["customer_age_group"] = self._get_row_value("customer_age_group", promo.get("_id"))
            promo["customer_gender"] = self._get_row_value("customer_gender", promo.get("_id"))
            promo["country"] = self._get_row_value("country", promo.get("_id"))
        eligible_statuses = {str(status).strip().casefold() for status in statuses}
        return [
            promo
            for promo in promotions
            if str(promo.get("status") or "").strip().casefold() in eligible_statuses
        ]

    def get_latest_stats(self, campaign_object_id, promotion_ids):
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

    def get_latest_followers(self, influencer_platform_pairs):
        _, _, followers = normalize_google_sheet_rows(self.rows, self.campaign_reference)
        return followers

    def _get_row_value(self, field_name: str, promotion_id: str) -> str:
        """Get field value for a specific promotion."""
        for row in self.rows:
            if str(row.get("promotionId")) == str(promotion_id):
                return str(row.get(field_name, "")) or ""
        return ""


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    # Try to find Excel file first, fall back to CSV if not found
    excel_path = find_tiktok_livestream_excel(ROOT)
    
    if excel_path:
        print("[INFO] Loading data from Excel file...")
        print(f"       File: {excel_path.name}")
        data_source = LivestreamExcelSource(excel_path)
        total_budget = data_source.total_budget
        print(f"       Total Campaign Budget: SGD {total_budget:,.2f}")
    else:
        print("[WARNING] Excel file not found, falling back to CSV...")
        csv_path = find_tiktok_livestream_csv(ROOT)
        if csv_path is None:
            raise FileNotFoundError("Neither TikTok livestream Excel nor CSV found in project folder")
        
        # Create a wrapper for CSV source to work like Excel source
        class LivestreamCsvSource:
            def __init__(self, csv_path: Path):
                self.csv_path = csv_path
                self.rows = list(csv.DictReader(csv_path.open("r", encoding="utf-8-sig", newline="")))
                self.total_budget = 5000.0

            def get_campaign(self, campaign_id: str):
                return {
                    "_id": "cmp_live_01",
                    "referenceNumber": campaign_id,
                    "name": "TikTok Livestream Campaign",
                    "goal": {"type": "Conversion"},
                    "budget": self.total_budget,
                    "currencyCode": "SGD",
                    "currencyConversionRate": 1,
                    "campaignAtisfyFee": 0,
                    "startDate": "2026-08-01",
                    "endDate": "2026-08-31",
                }

            def get_promotions(self, campaign_object_id, statuses):
                promotions, _, _ = normalize_google_sheet_rows(self.rows, "LIVE-01")
                for promo in promotions:
                    promo.setdefault("campaignId", "cmp_live_01")
                    promo.setdefault("status", "Payment Success")
                return promotions

            def get_latest_stats(self, campaign_object_id, promotion_ids):
                _, latest_stats, _ = normalize_google_sheet_rows(self.rows, "LIVE-01")
                return {k: {**v, "engagementRateByFollowers": v.get("engagementRateByFollowers", 0), "engagementRateByViews": v.get("engagementRateByViews", 0)} for k, v in latest_stats.items()}

            def get_latest_followers(self, influencer_platform_pairs):
                _, _, followers = normalize_google_sheet_rows(self.rows, "LIVE-01")
                return followers
        
        data_source = LivestreamCsvSource(csv_path)
        total_budget = data_source.total_budget
        print(f"       Total Campaign Budget: SGD {total_budget:,.2f}")

    config = load_config(ROOT / "config" / "report_config.json")
    report_data = build_report_data(data_source, "LIVE-01", config)

    output_dir = DEFAULT_REPORTS_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Check for custom output path from command line
    if len(sys.argv) > 1:
        out_path = Path(sys.argv[1])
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
        ("Timestamped location", output_dir / f"{out_path.stem}-{datetime.now().strftime('%H%M%S')}.docx"),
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
            continue
    
    if success_path and success_path.exists():
        print("\n[REPORT] Report Details:")
        print(f"         Path: {success_path.resolve()}")
        print(f"         Size: {success_path.stat().st_size} bytes")
        print(f"         Modified: {datetime.fromtimestamp(success_path.stat().st_mtime)}")
        sys.exit(0)
    else:
        print("[ERROR] Failed to generate report on any available path")
        sys.exit(1)
