from __future__ import annotations

import csv
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import openpyxl

import generate_livestream_report as runner
from campaign_report.data_sources import DataSource


class LivestreamRunnerTest(unittest.TestCase):
    def test_numeric_cells_accept_numbers_and_reject_non_numeric_values(self):
        for value in (12, 12.0, Decimal("12"), "12"):
            with self.subTest(value=value):
                self.assertEqual(runner.numeric_cell(value, "likes"), 12.0)
        self.assertEqual(runner.numeric_cell(None, "budget", 5000), 5000)
        self.assertEqual(runner.numeric_cell("", "views"), 0)
        for value in (datetime(2026, 9, 10), object(), "not a number"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "likes must contain a number"):
                    runner.numeric_cell(value, "likes")

    def test_workbook_zero_denominators_budget_and_demographic_aliases(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.xlsx"
            workbook = openpyxl.Workbook()
            data = workbook.active
            data.title = "data"
            data.append(["optional", "campaign_reference", "promotion_id", "platform", "job_title",
                         "likes", "comments", "shares", "followers", "views", "customerGender"])
            data.append([None, "CUSTOM-1", "promo-1", "TikTok", "Product demonstration", "10", 2, 3, 0, 0, "Female"])
            budget = workbook.create_sheet("campaign_budget")
            budget.append(["budget"])
            budget.append([0])
            workbook.save(path)
            workbook.close()
            source = runner.LivestreamExcelSource(path, campaign_reference="CUSTOM-1")
            self.assertIsInstance(source, DataSource)
            self.assertEqual(source.get_campaign_refunds("db-id", "CUSTOM-1"), [])
            self.assertEqual(source.total_budget, 0)
            self.assertEqual(source.rows[0]["engagement"], 15)
            self.assertEqual(source.rows[0]["engagement_rate_by_follower"], 0)
            self.assertEqual(source.rows[0]["engagement_rate_by_views"], 0)
            promotions = source.get_promotions("db-id", ("Payment Success",))
            self.assertEqual(promotions[0]["customer_gender"], "Female")

    def test_csv_filters_campaign_status_and_requested_stats(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.csv"
            with path.open("w", newline="", encoding="utf-8") as output:
                writer = csv.writer(output)
                writer.writerow(["campaign_reference", "promotion_id", "platform", "status", "job_title"])
                writer.writerow(["CUSTOM-1", "accepted", "TikTok", "Payment Success", "Product demonstration"])
                writer.writerow(["CUSTOM-1", "pending", "TikTok", "Pending", "Draft content"])
                writer.writerow(["OTHER", "other", "TikTok", "Payment Success", "Other campaign"])
            source = runner.LivestreamCsvSource(path, campaign_reference="CUSTOM-1")
            self.assertIsInstance(source, DataSource)
            self.assertEqual(source.get_campaign_refunds("db-id", "CUSTOM-1"), [])
            promotions = source.get_promotions("db-id", ("Payment Success",))
            self.assertEqual([p["_id"] for p in promotions], ["accepted"])
            self.assertEqual(promotions[0]["campaignId"], "db-id")
            self.assertEqual(set(source.get_latest_stats("db-id", ["accepted"])), {"accepted"})

    def test_livestream_requires_job_title_for_why_section(self):
        source = runner.LivestreamCsvSource.__new__(runner.LivestreamCsvSource)
        source.campaign_reference = "CUSTOM-1"
        source.rows = [{
            "campaign_reference": "CUSTOM-1", "promotionId": "promo-1",
            "platform": "TikTok", "promoFormat": "Livestream",
            "status": "Payment Success",
        }]
        with self.assertRaisesRegex(ValueError, "At least one job_title description is required"):
            source.get_promotions("db-id", ("Payment Success",))

    def test_one_campaign_level_job_title_does_not_fall_back_to_creator_names(self):
        source = runner.LivestreamCsvSource.__new__(runner.LivestreamCsvSource)
        source.campaign_reference = "CUSTOM-1"
        source.rows = [
            {"campaign_reference": "CUSTOM-1", "promotionId": "promo-1", "platform": "TikTok",
             "promoFormat": "Livestream", "status": "Payment Success",
             "job_title": "Campaign-wide product demonstration", "creator_name": "Creator One"},
            {"campaign_reference": "CUSTOM-1", "promotionId": "promo-2", "platform": "TikTok",
             "promoFormat": "Livestream", "status": "Payment Success",
             "job_title": None, "creator_name": "Creator Two"},
        ]
        promotions = source.get_promotions("db-id", ("Payment Success",))
        self.assertEqual([promotion["jobTitle"] for promotion in promotions],
                         ["Campaign-wide product demonstration", None])

    def test_maintained_workbook_generates_default_filename(self):
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            overview = {"Campaign Overview": {"Name": "Custom Campaign", "Campaign Type": "TikTok Livestream"}}

            def write_report(data, config, path, **kwargs):
                path.write_text("mock report")

            with patch.object(runner, "find_tiktok_livestream_excel", return_value=runner.ROOT / "templates" / runner.LIVESTREAM_WORKBOOK_FILENAME), \
                 patch.object(runner, "DEFAULT_REPORTS_DIR", output_dir), \
                 patch.object(runner, "load_dotenv"), \
                 patch.object(runner, "build_report_data", return_value=overview) as build, \
                 patch.object(runner, "generate_docx", side_effect=write_report), \
                 patch("sys.argv", ["generate_livestream_report.py", "--campaign-id", "CUSTOM-1"]):
                self.assertEqual(runner.main(), 0)
            self.assertEqual(build.call_args.args[1], "CUSTOM-1")
            self.assertEqual(build.call_args.args[0].campaign_reference, "CUSTOM-1")
            self.assertEqual(len(list(output_dir.glob("(CUSTOM_1)_(tiktok_livestream)_custom_campaign_*.docx"))), 1)

    def test_default_workbook_discovery_uses_script_directory(self):
        self.assertEqual(runner.find_tiktok_livestream_excel(),
                         runner.ROOT / "templates" / runner.LIVESTREAM_WORKBOOK_FILENAME)

    def test_missing_maintained_workbook_does_not_select_legacy_file(self):
        with tempfile.TemporaryDirectory() as directory:
            templates = Path(directory) / "templates"
            templates.mkdir()
            (templates / "old_tiktok_livestream.xlsx").touch()
            self.assertIsNone(runner.find_tiktok_livestream_excel(directory))
        with patch.object(runner, "find_tiktok_livestream_excel", return_value=None), \
             patch.object(runner, "load_dotenv"), \
             patch("sys.argv", ["generate_livestream_report.py"]):
            self.assertEqual(runner.main(), 2)


if __name__ == "__main__":
    unittest.main()
