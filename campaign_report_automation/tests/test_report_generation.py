from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

from campaign_report.config import load_config
from campaign_report.data_sources import FixtureDataSource, find_tiktok_livestream_csv
from campaign_report.formatting import compact_number
from campaign_report.metrics import build_report_data
from campaign_report.report_docx import (
    add_metric_definitions,
    add_metric_legend,
    add_summary,
    generate_docx,
)
from campaign_report.narratives import metric_definitions

ROOT = Path(__file__).resolve().parents[1]


class ReportGenerationTest(unittest.TestCase):
    def test_reference_metric_definitions_use_requested_text_and_font(self) -> None:
        doc = Document()
        definitions = metric_definitions()
        add_metric_definitions(doc, definitions)

        self.assertEqual(
            definitions[0][1],
            "Represents the total number of views across all posts, including repeated views. "
            "This metric reflects overall content exposure but does not count unique viewers.",
        )
        definition_paragraphs = doc.paragraphs[1:]
        for paragraph in definition_paragraphs:
            for run in paragraph.runs:
                self.assertEqual(run.font.name, "Poppins")
                self.assertEqual(run.font.size.pt, 10)

    def test_non_livestream_influencer_metrics_omit_interaction_counts(self) -> None:
        doc = Document()
        add_metric_legend(doc)

        definitions = [paragraph.text for paragraph in doc.paragraphs[1:]]
        self.assertEqual(
            definitions,
            [
                "1.   URL: Link to social media post",
                "2.   Fw: Followers",
                "3.   Reach: Total Views",
                "4.   Eng: Total Engagement",
                "5.   ERR(%): Engagement Rate By Reach",
                "6.   ERF(%): Engagement Rate By Followers",
            ],
        )

    def test_livestream_influencer_metrics_include_interaction_counts(self) -> None:
        doc = Document()
        add_metric_legend(doc, is_livestream=True)

        definitions = [paragraph.text for paragraph in doc.paragraphs[1:]]
        self.assertIn("4.   Like: Total Likes", definitions)
        self.assertIn("5.   Comment: Total Comments", definitions)
        self.assertIn("6.   Share: Total Shares", definitions)

    def test_missing_influencer_url_is_rendered_as_plain_na(self) -> None:
        doc = Document()
        from campaign_report.report_docx import add_influencer_table

        add_influencer_table(
            doc,
            [{"followers": 10, "views": 20, "total_engagement": 2}],
        )

        url_cell = doc.tables[0].cell(1, 0)
        self.assertEqual(url_cell.text, "NA")
        self.assertFalse(url_cell._tc.xpath(".//w:hyperlink"))

    def test_non_livestream_influencer_table_omits_interaction_columns(self) -> None:
        doc = Document()
        from campaign_report.report_docx import add_influencer_table

        add_influencer_table(doc, [{"followers": 10, "views": 20}])

        headers = [cell.text for cell in doc.tables[0].rows[0].cells]
        self.assertEqual(headers, ["URL", "Fw", "Reach", "Eng", "ERR(%)", "ERF(%)"])

    def test_livestream_influencer_table_keeps_interaction_columns(self) -> None:
        doc = Document()
        from campaign_report.report_docx import add_influencer_table

        add_influencer_table(
            doc,
            [{"followers": 10, "views": 20}],
            is_livestream=True,
        )

        headers = [cell.text for cell in doc.tables[0].rows[0].cells]
        self.assertEqual(
            headers,
            ["URL", "Fw", "Reach", "Like", "Comment", "Shar", "Eng", "ERR(%)", "ERF(%)"],
        )
        self.assertNotIn("%", doc.tables[0].cell(1, 7).text)
        self.assertNotIn("%", doc.tables[0].cell(1, 8).text)

    def test_summary_paragraph_has_no_leading_whitespace_or_bullet(self) -> None:
        doc = Document()
        add_summary(doc, ["  The campaign delivered impressive results."])

        paragraph = doc.tables[0].cell(0, 0).paragraphs[0]
        self.assertEqual(paragraph.text, "The campaign delivered impressive results.")
        self.assertEqual(paragraph.paragraph_format.left_indent.inches, 0)
        self.assertEqual(paragraph.paragraph_format.first_line_indent.inches, 0)

    def assert_table_centered_between_margins(self, doc, table) -> None:
        section = doc.sections[0]
        expected_width = int(
            (section.page_width - section.left_margin - section.right_margin) / 635
        )
        table_width = table._tbl.tblPr.find(qn("w:tblW"))
        grid_widths = [
            int(column.get(qn("w:w")))
            for column in table._tbl.xpath("./w:tblGrid/w:gridCol")
        ]
        self.assertEqual(table.alignment, WD_TABLE_ALIGNMENT.CENTER)
        self.assertEqual(int(table_width.get(qn("w:w"))), expected_width)
        self.assertEqual(sum(grid_widths), expected_width)
        for row in table.rows:
            self.assertEqual(
                [int(cell._tc.tcPr.tcW.get(qn("w:w"))) for cell in row.cells],
                grid_widths,
            )

    def test_excel_livestream_rates_budget_and_template_shape(self) -> None:
        from generate_livestream_report import LivestreamExcelSource

        xlsx = ROOT / "templates" / "tiktok_livestream_campaign_data_source_format - tiktok_livestream_campaign_data.xlsx"
        config = load_config(ROOT / "config" / "report_config.json")
        data = build_report_data(LivestreamExcelSource(xlsx), "LIVE-01", config)
        performance = data["Campaign Performance"]

        self.assertEqual(performance["Amount Spent"], 5000)
        self.assertGreater(performance["Engagement Rate By Reach"], 5)
        self.assertLess(performance["Engagement Rate By Reach"], 20)
        self.assertEqual(performance["Total Live Impressions"], 974000)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "livestream_template_report.docx"
            generate_docx(data, config, out)
            doc = Document(out)
            self.assertEqual(len(doc.tables), 5)
            self.assertEqual(len(doc.tables[2].rows), 11)
            self.assertEqual(len(doc.tables[3].rows), 11)
            self.assert_table_centered_between_margins(doc, doc.tables[2])
            self.assert_table_centered_between_margins(doc, doc.tables[3])
            self.assertIn("What You Did Best:", "\n".join(p.text for p in doc.paragraphs))
            self.assertEqual(sum(bool(doc.paragraphs[index].text.strip()) for index in range(69, 75)), 5)
            self.assertFalse(any(doc.paragraphs[index].text.strip() for index in range(24, 30)))
            summary_nodes = doc.paragraphs[1]._p.xpath(".//w:t")
            summary_text = "".join(node.text or "" for node in summary_nodes[1:6])
            self.assertEqual(
                summary_text,
                "The TikTok Livestream campaign delivered impressive results, achieving a "
                f"Total Reach of {compact_number(performance['Total Reach'])} "
                "and an outstanding "
                f"Total GMV Sale {data['Campaign Overview']['Currency']} "
                f"{performance['Total GMV']:,.0f}"
                "— a clear indicator of strong audience engagement and connection.",
            )
            for node in summary_nodes[1:6]:
                run_properties = node.getparent().find(qn("w:rPr"))
                self.assertEqual(run_properties.find(qn("w:rFonts")).get(qn("w:ascii")), "Poppins")
                self.assertEqual(run_properties.find(qn("w:sz")).get(qn("w:val")), "24")
            textbox_paragraph = summary_nodes[1].getparent().getparent()
            number_id = (
                textbox_paragraph.find(qn("w:pPr"))
                .find(qn("w:numPr"))
                .find(qn("w:numId"))
            )
            self.assertEqual(
                number_id.get(qn("w:val")),
                "1",
            )

    def test_docx_generation(self) -> None:
        config = load_config(ROOT / "config" / "report_config.json")
        source = FixtureDataSource(ROOT / "data" / "sample_campaign_fixture.json")
        data = build_report_data(source, "BBAG08", config)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.docx"
            generate_docx(data, config, out)
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 10000)
            doc = Document(out)
            influencer_table = next(table for table in doc.tables if len(table.columns) == 6)
            self.assert_table_centered_between_margins(doc, influencer_table)
            first_data_row = influencer_table.rows[1]
            self.assertEqual(first_data_row.cells[0].text, "Post 1")
            self.assertEqual(first_data_row.cells[2].text, "10322")
            self.assertEqual(first_data_row.cells[3].text, "435")
            hyperlink = first_data_row.cells[0]._tc.xpath(".//w:hyperlink")[0]
            relationship_id = hyperlink.get(qn("r:id"))
            self.assertEqual(
                first_data_row.cells[0].part.rels[relationship_id].target_ref,
                "https://example.com/post-1",
            )
            second_data_row = influencer_table.rows[2]
            self.assertEqual(second_data_row.cells[0].text, "Post 2")
            second_hyperlink = second_data_row.cells[0]._tc.xpath(".//w:hyperlink")[0]
            second_relationship_id = second_hyperlink.get(qn("r:id"))
            self.assertEqual(
                second_data_row.cells[0].part.rels[second_relationship_id].target_ref,
                "https://example.com/post-2",
            )

    def test_boosted_campaign_generates_organic_report(self) -> None:
        config = load_config(ROOT / "config" / "report_config.json")
        source = FixtureDataSource(ROOT / "data" / "sample_campaign_fixture.json")
        campaign = source.data["campaigns"][0]
        campaign["localCurrencyBudget"] = 12000
        campaign["isBoostingOpted"] = True
        campaign["boostingDetails"] = {"localCurrencyBudget": 3500}
        for promotion in source.data["promotions"]:
            promotion["type"] = "single"
        data = build_report_data(source, "BBAG08", config)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "organic_campaign_report.docx"
            generate_docx(data, config, out)
            doc = Document(out)
            paragraphs = "\n".join(paragraph.text for paragraph in doc.paragraphs)

            self.assertIn("Organic Campaign Report", paragraphs)
            self.assertIn("Total Budget: SGD 12K", paragraphs)
            self.assertIn("Organic Budget: SGD 8.5K", paragraphs)
            self.assertIn("Boosting Budget: SGD 3.5K", paragraphs)
            self.assertIn(
                "The Boosting Campaign Performance report will be shared after the boosting activity is complete.",
                paragraphs,
            )
            self.assertIn("This report only covers organic results.", paragraphs)

    def test_cross_post_sub_post_report_layout(self) -> None:
        config = load_config(ROOT / "config" / "report_config.json")
        source = FixtureDataSource(ROOT / "data" / "sample_campaign_fixture.json")
        source.data["campaigns"][0]["isBoostingOpted"] = False
        for index, promotion in enumerate(source.data["promotions"]):
            promotion["type"] = "cross-post" if index % 2 == 0 else "sub"
        data = build_report_data(source, "BBAG08", config)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cross_post_sub_post_report.docx"
            generate_docx(data, config, out)
            doc = Document(out)
            paragraphs = "\n".join(paragraph.text for paragraph in doc.paragraphs)

            self.assertIn("Campaign Report", paragraphs)
            self.assertIn("(Cross-Post)", paragraphs)
            self.assertIn("(Sub-Post)", paragraphs)
            self.assertIn("10 (5 Cross-Post, 5 Sub-Post)", paragraphs)
            creator_tables = [
                table
                for table in doc.tables
                if [cell.text for cell in table.rows[0].cells]
                == ["URL", "Fw", "Reach", "Eng", "ERR(%)", "ERF(%)"]
            ]
            self.assertEqual(len(creator_tables), 1)
            self.assertNotIn("%", creator_tables[0].cell(1, 4).text)
            self.assertNotIn("%", creator_tables[0].cell(1, 5).text)
            labels = [row.cells[0].text for row in creator_tables[0].rows[1:]]
            self.assertTrue(any(label.startswith("Cross-Post") for label in labels))
            self.assertTrue(any(label.startswith("Sub-Post") for label in labels))

    def test_docx_generation_with_template(self) -> None:
        config = load_config(ROOT / "config" / "report_config.json")
        source = FixtureDataSource(ROOT / "data" / "sample_campaign_fixture.json")
        data = build_report_data(source, "BBAG08", config)
        with tempfile.TemporaryDirectory() as tmp:
            template_path = Path(tmp) / "template.docx"
            template_doc = Document()
            header_paragraph = template_doc.sections[0].header.paragraphs[0]
            header_paragraph.text = "Template Header"
            footer_paragraph = template_doc.sections[0].footer.paragraphs[0]
            footer_paragraph.text = "Template Footer"
            template_doc.save(template_path)

            out = Path(tmp) / "report_with_template.docx"
            generate_docx(data, config, out, template_path)

            output_doc = Document(out)
            self.assertEqual(output_doc.sections[0].header.paragraphs[0].text, "Template Header")
            self.assertEqual(output_doc.sections[0].footer.paragraphs[0].text, "Template Footer")
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 10000)

    def test_docx_generation_uses_default_template(self) -> None:
        config = load_config(ROOT / "config" / "report_config.json")
        source = FixtureDataSource(ROOT / "data" / "sample_campaign_fixture.json")
        data = build_report_data(source, "BBAG08", config)
        template_path = ROOT / "templates" / "templet_for_Campaing_report.docx"
        self.assertTrue(template_path.exists(), "Expected default template to exist in templates")
        template_doc = Document(template_path)
        expected_header = [p.text for p in template_doc.sections[0].header.paragraphs]
        expected_footer = [p.text for p in template_doc.sections[0].footer.paragraphs]

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report_with_auto_template.docx"
            generate_docx(data, config, out)

            output_doc = Document(out)
            self.assertEqual([p.text for p in output_doc.sections[0].header.paragraphs], expected_header)
            self.assertEqual([p.text for p in output_doc.sections[0].footer.paragraphs], expected_footer)
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 10000)

    def test_tiktok_livestream_sheet_rows_are_normalized(self) -> None:
        from campaign_report.data_sources import normalize_google_sheet_rows

        rows = [{
            "campaignId": "cmp_live_01",
            "promotionId": "promo_live_01",
            "status": "Payment Success",
            "influencerId": "inf_101",
            "promoPlatform": "TikTok",
            "promoFormat": "Livestream",
            "earnings": 2500,
            "jobTitle": "Live stream demo",
            "jobUrl": "https://example.com/live/1",
            "views": 9876,
            "engagement": 634,
            "engagementRateByViews": 6.42,
            "engagementRateByFollowers": 2.11,
            "promotionalImpactScore": 41,
            "followers": 30100,
        }]

        promotions, latest_stats, followers = normalize_google_sheet_rows(rows, "cmp_live_01")

        self.assertEqual(promotions[0]["promoPlatform"], "TikTok")
        self.assertEqual(promotions[0]["promoFormat"], "Livestream")
        self.assertEqual(latest_stats["promo_live_01"]["views"], 9876)
        self.assertEqual(followers[("inf_101", "TikTok")], 30100)
        self.assertEqual(promotions[0]["campaign_budget"], 0)
        self.assertEqual(promotions[0]["total_gmv"], 0)

    def test_livestream_csv_finder_detects_project_csv(self) -> None:
        sheet_path = find_tiktok_livestream_csv(ROOT)
        self.assertIsNotNone(sheet_path)
        self.assertTrue(sheet_path.exists())
        self.assertIn("tiktok", sheet_path.name.lower())
        self.assertIn("livestream", sheet_path.name.lower())

    def test_livestream_campaign_uses_campaign_budget_for_cpr_and_cpe(self) -> None:
        class LivestreamSource:
            def get_campaign(self, campaign_id):
                return {
                    "_id": "cmp_live_02",
                    "referenceNumber": "LIVE-02",
                    "name": "TikTok Livestream Campaign",
                    "goal": {"type": "Awareness"},
                    "budget": 50000,
                    "currencyCode": "USD",
                    "currencyConversionRate": 1,
                    "campaignAtisfyFee": 0,
                    "startDate": "2026-08-01",
                    "endDate": "2026-08-31",
                }

            def get_promotions(self, campaign_object_id, statuses):
                return [{
                    "_id": "promo_live_02",
                    "campaignId": campaign_object_id,
                    "status": "Payment Success",
                    "influencerId": "inf_201",
                    "promoPlatform": "TikTok",
                    "promoFormat": "Livestream",
                    "earnings": 1500,
                    "jobTitle": "TikTok live launch",
                    "jobUrl": "https://example.com/live/2",
                }]

            def get_latest_stats(self, campaign_object_id, promotion_ids):
                return {
                    "promo_live_02": {
                        "promotionId": "promo_live_02",
                        "views": 2000,
                        "engagement": 200,
                        "engagementRateByViews": 10,
                        "engagementRateByFollowers": 2,
                        "promotionalImpactScore": 50,
                    }
                }

            def get_latest_followers(self, influencer_platform_pairs):
                return {("inf_201", "TikTok"): 30000}

        config = load_config(ROOT / "config" / "report_config.json")
        data = build_report_data(LivestreamSource(), "LIVE-02", config)

        self.assertEqual(data["Campaign Overview"]["Total Budget"], 50000)
        self.assertEqual(data["Campaign Performance"]["Cost Per Reach (CPR)"], 25.0)
        self.assertEqual(data["Campaign Performance"]["Cost Per Engagement (CPE)"], 250.0)

    def test_livestream_report_output_includes_gmv_demographics_section(self) -> None:
        class CsvLivestreamSource:
            def __init__(self, csv_path: Path):
                self.csv_path = csv_path

            def get_campaign(self, campaign_id):
                return {
                    "_id": "cmp_live_01",
                    "referenceNumber": campaign_id,
                    "name": "TikTok Livestream Campaign",
                    "goal": {"type": "Awareness"},
                    "budget": 50000,
                    "currencyCode": "USD",
                    "currencyConversionRate": 1,
                    "campaignAtisfyFee": 0,
                    "startDate": "2026-08-01",
                    "endDate": "2026-08-31",
                }

            def get_promotions(self, campaign_object_id, statuses):
                with self.csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
                    rows = list(csv.DictReader(handle))
                return [
                    {
                        "_id": row["promotionId"],
                        "campaignId": row["campaign_id"],
                        "status": row.get("status") or "Payment Success",
                        "influencerId": row["influencerId"],
                        "promoPlatform": row["platform"],
                        "promoFormat": row["promoFormat"],
                        "jobTitle": row["creator_name"],
                        "jobUrl": row["profile_url"],
                        "creatorName": row["creator_name"],
                        "followers": int(row["followers"]),
                        "views": int(row["views"]),
                        "likes": int(row["likes"]),
                        "comments": int(row["comments"]),
                        "shares": int(row["shares"]),
                        "is_follower": int(row["is_follower"]),
                        "non_follower": int(row["non_follower"]),
                        "items_sold": int(row["items_sold"]),
                        "average_selling_price": float(row["average_selling_price"]),
                        "customer_order_count": int(row["customer_order_count"]),
                        "total_gmv": float(row["total_gmv"]),
                        "campaign_budget": float(row["campaign_budget"]),
                    }
                    for row in rows
                ]

            def get_latest_stats(self, campaign_object_id, promotion_ids):
                with self.csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
                    rows = list(csv.DictReader(handle))
                stats = {}
                for row in rows:
                    stats[row["promotionId"]] = {
                        "promotionId": row["promotionId"],
                        "views": int(row["views"]),
                        "engagement": int(row["engagement"]),
                        "engagementRateByViews": float(row["engagement_rate_by_views"]),
                        "engagementRateByFollowers": float(row["engagement_rate_by_follower"]),
                        "promotionalImpactScore": 50,
                    }
                return stats

            def get_latest_followers(self, influencer_platform_pairs):
                with self.csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
                    rows = list(csv.DictReader(handle))
                followers = {}
                for row in rows:
                    followers[(row["influencerId"], row["platform"])] = int(row["followers"])
                return followers

        csv_path = find_tiktok_livestream_csv(ROOT) or ROOT / "templates" / "tiktok_livestream_campaign_data.csv"
        config = load_config(ROOT / "config" / "report_config.json")
        data = build_report_data(CsvLivestreamSource(csv_path), "cmp_live_01", config)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "livestream_report.docx"
            generate_docx(data, config, out)
            doc = Document(out)
            text = "\n".join(paragraph.text for paragraph in doc.paragraphs)
            self.assertIn("TikTok Influencer GMV Sales & Customer Demographics", text)
            self.assertEqual(data["Campaign Overview"]["Campaign Type"], "TikTok Livestream")


if __name__ == "__main__":
    unittest.main()
