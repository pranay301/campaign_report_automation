from __future__ import annotations

import unittest
import json
from pathlib import Path

from campaign_report.config import load_config
from campaign_report.data_sources import MergedDataSource, MongoDataSource
from campaign_report.metrics import build_report_data
from generate_report import detect_report_type


ROOT = Path(__file__).resolve().parents[1]


class FakeCollection:
    def __init__(self, *, find_one_result=None, find_result=None, aggregate_result=None):
        self.find_one_result = find_one_result
        self.find_result = list(find_result or [])
        self.aggregate_result = list(aggregate_result or [])
        self.find_one_calls = 0
        self.find_calls = 0
        self.aggregate_calls = 0
        self.last_pipeline = None

    def find_one(self, query):
        self.find_one_calls += 1
        return self.find_one_result

    def find(self, query):
        self.find_calls += 1
        self.last_find_query = query
        return list(self.find_result)

    def aggregate(self, pipeline):
        self.aggregate_calls += 1
        self.last_pipeline = pipeline
        return list(self.aggregate_result)


class DataSourceOptimizationTest(unittest.TestCase):
    def _mongo_source(self) -> MongoDataSource:
        source = MongoDataSource.__new__(MongoDataSource)
        source.campaigns_col = FakeCollection(
            find_one_result={"_id": "campaign-1", "referenceNumber": "REF-1"}
        )
        source.promotions_col = FakeCollection(
            find_result=[{"_id": "promotion-1", "campaignId": "campaign-1"}]
        )
        source.promo_sets_col = FakeCollection(find_one_result=None)
        source.promotional_stats_col = FakeCollection()
        source.followers_col = FakeCollection()
        source.campaign_payments_history_col = FakeCollection()
        source._campaign_cache = {}
        source._promotions_cache = {}
        source._livestream_promo_set_cache = {}
        source._livestream_sheet_cache = {}
        return source

    def test_repeated_detection_and_build_reads_hit_mongo_once(self) -> None:
        source = self._mongo_source()
        statuses = ("Payment Success", "Completed")

        source.get_campaign("REF-1")
        source.get_campaign("REF-1")
        source.is_tiktok_livestream_campaign("campaign-1")
        source.is_tiktok_livestream_campaign("campaign-1")
        source.get_promotions("campaign-1", statuses)
        source.get_promotions("campaign-1", statuses)

        self.assertEqual(source.campaigns_col.find_one_calls, 1)
        self.assertEqual(source.promo_sets_col.find_one_calls, 1)
        self.assertEqual(source.promotions_col.find_calls, 1)

    def test_complete_standard_flow_uses_six_database_round_trips(self) -> None:
        fixture = json.loads(
            (ROOT / "data" / "sample_campaign_fixture.json").read_text(encoding="utf-8")
        )
        source = self._mongo_source()
        source.campaigns_col.find_one_result = fixture["campaigns"][0]
        source.promotions_col.find_result = fixture["promotions"]
        source.promotional_stats_col.aggregate_result = fixture["promotional_stats"]
        source.followers_col.aggregate_result = fixture["influencer_followers"]
        config = load_config(ROOT / "config" / "report_config.json")

        campaign = source.get_campaign("BBAG08")
        report_type = detect_report_type(source, campaign, config)
        report = build_report_data(source, "BBAG08", config)

        self.assertEqual(report_type, "Standard")
        self.assertEqual(report["Campaign Overview"]["Campaign Type"], "Standard")
        self.assertEqual(source.campaigns_col.find_one_calls, 1)
        self.assertEqual(source.promo_sets_col.find_one_calls, 1)
        self.assertEqual(source.promotions_col.find_calls, 1)
        self.assertEqual(source.promotional_stats_col.aggregate_calls, 1)
        self.assertEqual(source.followers_col.aggregate_calls, 1)
        self.assertEqual(source.campaign_payments_history_col.find_calls, 1)

    def test_refund_query_matches_campaign_id_or_reference_number(self) -> None:
        source = self._mongo_source()
        source.campaign_payments_history_col.find_result = [
            {"payment_mode": "refund", "usdAmount": -100}
        ]

        rows = source.get_campaign_refunds("campaign-1", "REF-1")

        query = source.campaign_payments_history_col.last_find_query
        self.assertEqual(rows[0]["usdAmount"], -100)
        self.assertEqual(query["payment_mode"], "refund")
        self.assertIn(
            {"campaignId": {"$in": ["campaign-1"]}}, query["$or"]
        )
        self.assertIn({"campaignReferenceNumber": "REF-1"}, query["$or"])

    def test_stats_and_follower_queries_deduplicate_inputs(self) -> None:
        source = self._mongo_source()

        source.get_latest_stats(
            "campaign-1", ["promotion-1", "promotion-1", "promotion-2"]
        )
        source.get_latest_followers(
            [("creator-1", "Instagram"), ("creator-1", "Instagram")]
        )

        stats_match = source.promotional_stats_col.last_pipeline[0]["$match"]
        follower_match = source.followers_col.last_pipeline[0]["$match"]
        self.assertEqual(
            stats_match["promotionId"]["$in"], ["promotion-1", "promotion-2"]
        )
        self.assertEqual(len(follower_match["$or"]), 1)

    def test_merged_source_does_not_query_sheet_only_followers(self) -> None:
        class BaseSource:
            def __init__(self):
                self.requested_pairs = None

            def get_latest_followers(self, pairs):
                self.requested_pairs = pairs
                return {("db-creator", "Instagram"): 100}

        row = {
            "campaign_reference": "REF-1",
            "promotion_id": "outside-1",
            "status": "Payment Success",
            "influencer_id": "sheet-creator",
            "platform": "Instagram",
            "promo_format": "Reel",
            "promotion_type": "single",
            "earnings": 10,
            "job_title": "External promotion",
            "job_url": "https://example.com/post",
            "followers": 500,
            "views": 100,
            "engagement": 10,
            "engagement_rate_by_followers": 2,
            "engagement_rate_by_views": 10,
            "promotional_impact_score": 1,
            "collected_at": "2026-08-20",
        }
        base = BaseSource()
        source = MergedDataSource(base, [row], "REF-1", "campaign-1")

        result = source.get_latest_followers(
            [
                ("sheet-creator", "Instagram"),
                ("db-creator", "Instagram"),
                ("db-creator", "Instagram"),
            ]
        )

        self.assertEqual(base.requested_pairs, [("db-creator", "Instagram")])
        self.assertEqual(result[("sheet-creator", "Instagram")], 500)

    def test_merged_source_matches_sheet_followers_ignoring_platform_case(self) -> None:
        class BaseSource:
            def get_latest_followers(self, pairs):
                self.requested_pairs = pairs
                return {}

        row = {
            "campaign_reference": "REF-1",
            "promotion_id": "outside-1",
            "status": "Payment Success",
            "influencer_id": "sheet-creator",
            "platform": "instagram",
            "promo_format": "Reel",
            "promotion_type": "single",
            "earnings": 10,
            "job_title": "External promotion",
            "job_url": "https://example.com/post",
            "followers": 500,
            "views": 100,
            "engagement": 10,
            "engagement_rate_by_followers": 2,
            "engagement_rate_by_views": 10,
            "promotional_impact_score": 1,
            "collected_at": "2026-08-20",
        }
        base = BaseSource()
        source = MergedDataSource(base, [row], "REF-1", "campaign-1")

        result = source.get_latest_followers([("sheet-creator", "Instagram")])

        self.assertEqual(getattr(base, "requested_pairs", None), None)
        self.assertEqual(result[("sheet-creator", "Instagram")], 500)

    def test_mongo_follower_lookup_is_case_insensitive(self) -> None:
        source = self._mongo_source()
        source.followers_col.aggregate_result = [
            {
                "influencerId": "creator-1",
                "platform": "instagram",
                "followers": 12000,
                "collectedAt": "2026-08-20",
            }
        ]

        result = source.get_latest_followers([("creator-1", "Instagram")])

        follower_match = source.followers_col.last_pipeline[0]["$match"]["$or"][0]
        self.assertEqual(result[("creator-1", "Instagram")], 12000)
        self.assertEqual(follower_match["platform"]["$options"], "i")


if __name__ == "__main__":
    unittest.main()
