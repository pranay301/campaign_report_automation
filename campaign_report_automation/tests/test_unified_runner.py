from __future__ import annotations

import unittest
import openpyxl
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from campaign_report.config import load_config
from campaign_report.data_sources import (
    OUT_OF_PLATFORM_FIELDS,
    FixtureDataSource,
    MergedDataSource,
)
from campaign_report.metrics import build_report_data
from generate_report import (
    DEFAULT_REPORTS_DIR,
    build_report_filename,
    ask_out_of_platform_promotions,
    confirm_livestream_sheet,
    detect_report_type,
)
from generate_livestream_report import LivestreamExcelSource

ROOT = Path(__file__).resolve().parents[1]


class UnifiedRunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config(ROOT / "config" / "report_config.json")
        self.source = FixtureDataSource(ROOT / "data" / "sample_campaign_fixture.json")
        self.campaign = self.source.data["campaigns"][0]

    def test_detects_standard_single_campaign(self) -> None:
        self.campaign["isBoostingOpted"] = False
        for promotion in self.source.data["promotions"]:
            promotion["type"] = "single"

        with patch.object(
            self.source,
            "get_promotions",
            return_value=list(self.source.data["promotions"]),
        ):
            report_type = detect_report_type(self.source, self.campaign, self.config)

        self.assertEqual(report_type, "Standard")

    def test_report_filename_uses_uppercase_reference_type_name_and_timestamp(self) -> None:
        self.assertEqual(
            build_report_filename(
                "bbag08",
                "Organic Campaign",
                "TOTO Mid-Year Sale 2026",
                datetime(2026, 8, 20, 15, 42, 8),
            ),
            "(BBAG08)_(organic_campaign)_toto_mid_year_sale_2026_2026-08-20_15-42-08.docx",
        )

    def test_default_reports_directory_is_requested_destination(self) -> None:
        self.assertEqual(DEFAULT_REPORTS_DIR, Path(r"D:\campaign_report_automation\reports"))

    def test_detects_boosted_single_campaign(self) -> None:
        self.campaign["isBoostingOpted"] = True
        for promotion in self.source.data["promotions"]:
            promotion["type"] = "single"

        self.assertEqual(
            detect_report_type(self.source, self.campaign, self.config),
            "Organic Campaign",
        )

    def test_detects_cross_post_and_sub_post_before_boosting(self) -> None:
        self.campaign["isBoostingOpted"] = True
        for index, promotion in enumerate(self.source.data["promotions"]):
            promotion["type"] = "cross-post" if index % 2 == 0 else "sub"

        self.assertEqual(
            detect_report_type(self.source, self.campaign, self.config),
            "Cross-Posted & Sub post Campaign",
        )

    def test_sub_post_alone_does_not_select_boosted_single_report(self) -> None:
        self.campaign["isBoostingOpted"] = True
        for promotion in self.source.data["promotions"]:
            promotion["type"] = "sub"

        self.assertEqual(
            detect_report_type(self.source, self.campaign, self.config),
            "Standard",
        )

    def test_ineligible_status_does_not_affect_campaign_classification(self) -> None:
        self.campaign["isBoostingOpted"] = False
        for promotion in self.source.data["promotions"]:
            promotion["type"] = "single"
        self.source.data["promotions"][0]["type"] = "cross-post"
        self.source.data["promotions"][0]["status"] = "Draft"
        self.source.data["promotions"][1]["type"] = "sub"
        self.source.data["promotions"][1]["status"] = "Rejected"
        with patch.object(
            self.source,
            "get_promotions",
            return_value=list(self.source.data["promotions"]),
        ):
            report_type = detect_report_type(self.source, self.campaign, self.config)

        self.assertEqual(report_type, "Standard")

    def test_mongo_style_livestream_detector_has_priority(self) -> None:
        class LivestreamDetectedSource:
            def is_tiktok_livestream_campaign(self, campaign_object_id):
                return True

            def get_promotions(self, campaign_object_id, statuses):
                raise AssertionError("Promotions should not be queried after livestream detection")

        self.assertEqual(
            detect_report_type(LivestreamDetectedSource(), self.campaign, self.config),
            "TikTok Livestream",
        )

    def test_livestream_confirmation_accepts_enter_and_rejects_cancel(self) -> None:
        with patch("builtins.input", return_value=""):
            self.assertTrue(confirm_livestream_sheet(ROOT / "sheet.xlsx", "LIVE-01"))
        with patch("builtins.input", return_value="CANCEL"):
            self.assertFalse(confirm_livestream_sheet(ROOT / "sheet.xlsx", "LIVE-01"))

    def test_out_of_platform_question_accepts_yes_and_no(self) -> None:
        with patch("builtins.input", return_value="yes"):
            self.assertTrue(ask_out_of_platform_promotions())
        with patch("builtins.input", return_value="no"):
            self.assertFalse(ask_out_of_platform_promotions())

    def test_out_of_platform_rows_are_merged_with_database_data(self) -> None:
        row = {
            "campaign_reference": "BBAG08",
            "promotion_id": "outside_01",
            "status": "Payment Success",
            "influencer_id": "outside_creator_01",
            "platform": "Instagram",
            "promo_format": "Reel",
            "promotion_type": "single",
            "earnings": 200,
            "job_title": "Out-of-platform creator reel",
            "job_url": "https://example.com/outside-01",
            "followers": 5000,
            "views": 1000,
            "engagement": 100,
            "engagement_rate_by_followers": 2,
            "engagement_rate_by_views": 10,
            "promotional_impact_score": 25,
            "collected_at": "2026-08-20",
        }
        merged = MergedDataSource(
            self.source,
            [row],
            "BBAG08",
            self.campaign["_id"],
        )

        report = build_report_data(merged, "BBAG08", self.config)

        self.assertEqual(report["Campaign Overview"]["Pieces of Content Submitted"], 11)
        self.assertEqual(report["Campaign Performance"]["Total Reach"], 32371)

    def test_out_of_platform_rows_require_every_template_field(self) -> None:
        with self.assertRaisesRegex(ValueError, "missing required column.*job_url"):
            MergedDataSource(
                self.source,
                [{"campaign_reference": "BBAG08"}],
                "BBAG08",
                self.campaign["_id"],
            )

    def test_minimal_out_of_platform_rows_generate_missing_metadata(self) -> None:
        rows = [
            {
                "campaign_reference": "BBAG08",
                "promo_format": "Video",
                "promotion_type": "single",
                "earnings": 100,
                "job_title": "Creator product demonstration",
                "job_url": "https://www.tiktok.com/@outside_creator/video/1001",
                "followers": 5000,
                "views": 100,
                "engagement": 10,
                "engagement_rate_by_followers": 0.2,
                "engagement_rate_by_views": 10,
            },
            {
                "campaign_reference": "BBAG08",
                "promo_format": "Story",
                "promotion_type": "single",
                "earnings": 50,
                "job_title": "Creator follow-up story",
                "job_url": "https://www.tiktok.com/@outside_creator/video/1002",
                "followers": 5000,
                "views": 200,
                "engagement": 20,
                "engagement_rate_by_followers": 0.4,
                "engagement_rate_by_views": 10,
            },
        ]

        merged = MergedDataSource(
            self.source, rows, "BBAG08", self.campaign["_id"]
        )
        report = build_report_data(merged, "BBAG08", self.config)

        first, second = merged.sheet_promotions
        self.assertEqual(tuple(rows[0]), OUT_OF_PLATFORM_FIELDS)
        self.assertEqual(first["status"], "Payment Success")
        self.assertEqual(first["promoPlatform"], "TikTok")
        self.assertEqual(first["influencerId"], "tiktok:@outside_creator")
        self.assertEqual(first["influencerId"], second["influencerId"])
        self.assertNotEqual(first["_id"], second["_id"])
        self.assertEqual(report["Campaign Overview"]["Pieces of Content Submitted"], 12)
        self.assertEqual(report["Campaign Overview"]["Unique Influencers Activated"], 11)
        self.assertEqual(report["Campaign Performance"]["Total Reach"], 31671)
        self.assertIn("Story", report["Format-wise Performance"]["TikTok"])

    def test_out_of_platform_rejects_duplicate_creator_format(self) -> None:
        base_row = {
            "campaign_reference": "BBAG08",
            "promo_format": "Video",
            "promotion_type": "single",
            "earnings": 100,
            "job_title": "Creator product demonstration",
            "followers": 5000,
            "views": 100,
            "engagement": 10,
            "engagement_rate_by_followers": 0.2,
            "engagement_rate_by_views": 10,
        }
        rows = [
            {
                **base_row,
                "job_url": "https://www.tiktok.com/@outside_creator/video/1001",
            },
            {
                **base_row,
                "job_url": "https://www.tiktok.com/@outside_creator/video/1002",
            },
        ]

        with self.assertRaisesRegex(ValueError, "only one job per format"):
            MergedDataSource(
                self.source, rows, "BBAG08", self.campaign["_id"]
            )

    def test_livestream_sheet_keeps_database_campaign_metadata(self) -> None:
        workbook = (
            ROOT
            / "templates"
            / "tiktok_livestream_campaign_data_source_format.xlsx"
        )
        source_workbook = openpyxl.load_workbook(workbook, read_only=True, data_only=True)
        headers = [cell.value for cell in source_workbook["data"][1]]
        reference = str(source_workbook["data"].cell(2, headers.index("campaign_reference") + 1).value)
        source_workbook.close()
        campaign = {
            "_id": "mongo_campaign_id",
            "referenceNumber": reference,
            "name": "Database Livestream Name",
            "budget": 7500,
            "isBoostingOpted": True,
        }
        source = LivestreamExcelSource(
            workbook,
            campaign=campaign,
            campaign_reference=reference,
        )

        loaded = source.get_campaign(reference)
        promotions = source.get_promotions(loaded["_id"], self.config.promotion_statuses)

        self.assertEqual(loaded["_id"], "mongo_campaign_id")
        self.assertEqual(loaded["name"], "Database Livestream Name")
        self.assertTrue(promotions)
        self.assertTrue(all(promotion["campaignId"] == "mongo_campaign_id" for promotion in promotions))


if __name__ == "__main__":
    unittest.main()
