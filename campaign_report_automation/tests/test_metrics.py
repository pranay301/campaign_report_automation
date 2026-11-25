from __future__ import annotations

import unittest
from unittest.mock import patch
from datetime import date
from pathlib import Path

from campaign_report.config import load_config
from campaign_report.data_sources import FixtureDataSource
from campaign_report.metrics import build_report_data, join_display, promotion_report_url
from campaign_report.narratives import (
    best_metric_against_benchmark,
    benchmark_sentence,
    build_narratives,
    next_steps,
    suggested_budget_range,
    suggested_campaign_period,
    suggested_creator_strategy,
    suggested_platform_mix,
)

ROOT = Path(__file__).resolve().parents[1]


class MetricsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config(ROOT / "config" / "report_config.json")
        self.source = FixtureDataSource(ROOT / "data" / "sample_campaign_fixture.json")

    def test_core_campaign_metrics_match_fixture(self) -> None:
        data = build_report_data(self.source, "BBAG08", self.config)
        perf = data["Campaign Performance"]
        self.assertEqual(perf["Total Reach"], 31371)
        self.assertEqual(perf["Total Engagement"], 1635)
        self.assertAlmostEqual(perf["Engagement Rate By Reach"], 5.21)
        self.assertAlmostEqual(perf["Engagement Rate By Follower"], 1.23)
        self.assertAlmostEqual(perf["Amount Spent"], 5000)

    def test_next_steps_apply_budget_creator_projection_and_period_rules(self) -> None:
        data = build_report_data(self.source, "BBAG08", self.config)

        result = next_steps(data, self.config, generated_on=date(2026, 8, 24))

        self.assertIn("SGD 15K–25K", result["lead"])
        self.assertIn("Instagram and TikTok collectively delivered 31.4K reach", result["lead"])
        self.assertIn("maintaining the proven Instagram Reels and TikTok Videos mix", result["allocation"])
        self.assertIn("maintaining the current creator pool of 10 creators", result["allocation"])
        self.assertEqual(
            result["projected_reach"],
            "71K–141K total reach (~2.3x–4.5x current reach)",
        )
        self.assertEqual(
            result["projected_engagement"],
            "3.4K–6.9K total engagements (~2.1x–4.2x current engagement), while targeting a lower CPE",
        )
        self.assertIn("December 2026–January 2027 period", result["in_short"])

    def test_next_step_budget_and_creator_boundaries(self) -> None:
        self.assertEqual(suggested_budget_range(1_000), (15_000, 25_000))
        self.assertEqual(suggested_budget_range(10_000), (15_000, 25_000))
        self.assertEqual(suggested_budget_range(12_301), (25_000, 37_000))
        self.assertEqual(suggested_creator_strategy(4), "expanding the creator pool to 8–12 creators")
        self.assertEqual(suggested_creator_strategy(5), "expanding the creator pool to 10–15 creators")
        self.assertEqual(suggested_creator_strategy(9), "expanding the creator pool to 10–15 creators")
        self.assertEqual(suggested_creator_strategy(10), "maintaining the current creator pool of 10 creators")
        self.assertEqual(suggested_creator_strategy(16), "maintaining the current creator pool of 16 creators")

    def test_next_step_platform_mix_rules(self) -> None:
        instagram = {"Format-wise Performance": {"Instagram": {"Reels": {}}}}
        tiktok = {"Format-wise Performance": {"TikTok": {"Videos": {}}}}
        mixed = {
            "Format-wise Performance": {
                "Instagram": {"Reels": {}},
                "TikTok": {"Videos": {}},
            }
        }

        self.assertEqual(
            suggested_platform_mix(instagram),
            "retaining Instagram Reels and adding TikTok Videos",
        )
        self.assertEqual(
            suggested_platform_mix(tiktok),
            "retaining TikTok Videos and adding Instagram Reels",
        )
        self.assertEqual(
            suggested_platform_mix(mixed),
            "maintaining the proven Instagram Reels and TikTok Videos mix",
        )

    def test_next_step_period_uses_generation_day_cutoff(self) -> None:
        self.assertEqual(
            suggested_campaign_period(date(2026, 8, 15)),
            "November 2026–December 2026",
        )
        self.assertEqual(
            suggested_campaign_period(date(2026, 8, 16)),
            "December 2026–January 2027",
        )

    def test_summary_uses_metric_that_performs_best_against_benchmark(self) -> None:
        data = build_report_data(self.source, "BBAG08", self.config)
        narratives = build_narratives(data, self.config, use_ai=False)

        self.assertEqual(
            narratives["summary"],
            [
                "The campaign delivered impressive results, achieving a total reach of "
                "31.4K and an outstanding Cost Per Reach of SGD 0.16—a clear indicator "
                "of strong audience engagement and connection."
            ],
        )

    def test_best_summary_metric_can_select_each_supported_kpi(self) -> None:
        benchmarks = {
            "err": (3.0, 8.0),
            "erf": (0.5, 1.5),
            "cpe": (1.5, 2.0),
            "cpr": (0.2, 0.3),
        }
        base = {
            "Cost Per Reach (CPR)": 0.3,
            "Cost Per Engagement (CPE)": 2.0,
            "Engagement Rate By Reach": 3.0,
            "Engagement Rate By Follower": 0.5,
        }
        cases = [
            ("Cost Per Reach (CPR)", 0.1, "Cost Per Reach"),
            ("Cost Per Engagement (CPE)", 0.5, "Cost Per Engagement"),
            ("Engagement Rate By Reach", 16.0, "Avg. Engagement Rate By Reach"),
            (
                "Engagement Rate By Follower",
                3.0,
                "Avg. Engagement Rate By Followers",
            ),
        ]

        for metric, value, expected_label in cases:
            performance = dict(base)
            performance[metric] = value
            label, _ = best_metric_against_benchmark(
                performance, "SGD", benchmarks
            )
            self.assertEqual(label, expected_label)

    def test_benchmark_analysis_uses_metric_specific_scenarios(self) -> None:
        rate_benchmark = (3.0, 8.0)
        cost_benchmark = (0.2, 0.3)
        cases = [
            ("ERR", 5.0, rate_benchmark, True, None, "reflects healthy audience interaction"),
            ("ERR", 9.0, rate_benchmark, True, None, "exceeded the benchmark"),
            ("ERR", 2.0, rate_benchmark, True, None, "sits below the benchmark"),
            ("FER", 5.0, rate_benchmark, True, None, "solid creator-audience alignment"),
            ("FER", 9.0, rate_benchmark, True, None, "outperformed the benchmark"),
            ("FER", 2.0, rate_benchmark, True, None, "follower engagement was below"),
            ("CPE", 0.25, cost_benchmark, False, "SGD", "CPE sits within benchmark"),
            ("CPE", 0.10, cost_benchmark, False, "SGD", "achieved a CPE below the industry benchmark"),
            ("CPE", 0.40, cost_benchmark, False, "SGD", "is above benchmark"),
            ("CPR", 0.25, cost_benchmark, False, "SGD", "cost per reach remained within benchmark"),
            ("CPR", 0.10, cost_benchmark, False, "SGD", "cost per reach below the industry benchmark"),
            ("CPR", 0.40, cost_benchmark, False, "SGD", "sits above benchmark"),
        ]

        for label, value, benchmark, higher_is_better, currency, expected in cases:
            analysis = benchmark_sentence(
                label,
                value,
                benchmark,
                higher_is_better,
                currency,
            )
            self.assertIn(expected, analysis)

    def test_influencer_rows_use_per_promotion_metrics_and_submitted_job_urls(self) -> None:
        first_stat = self.source.data["promotional_stats"][0]
        first_stat.update({"reactions": 300, "comments": 80, "shares": 55})

        data = build_report_data(self.source, "BBAG08", self.config)
        rows = data["Influencers-wise Performance"]
        first_row = rows[0]

        self.assertEqual(first_row["profile_url"], "https://example.com/post-1")
        self.assertEqual(first_row["views"], 10322)
        self.assertEqual(first_row["likes"], 300)
        self.assertEqual(first_row["comments"], 80)
        self.assertEqual(first_row["shares"], 55)
        self.assertEqual(first_row["total_engagement"], 435)
        self.assertAlmostEqual(first_row["engagementRateByViews"], 4.21)
        self.assertAlmostEqual(first_row["engagementRateByFollowers"], 3.89)
        self.assertEqual(
            sum(row["views"] for row in rows),
            data["Campaign Performance"]["Total Reach"],
        )
        self.assertEqual(
            sum(row["total_engagement"] for row in rows),
            data["Campaign Performance"]["Total Engagement"],
        )
        self.assertEqual(first_row["followers"], 11174)
        self.assertEqual(first_row["platform"], "Instagram")

    def test_follower_counts_resolve_when_platform_casing_differs(self) -> None:
        for promotion in self.source.data["promotions"]:
            if promotion["promoPlatform"].lower() == "instagram":
                promotion["promoPlatform"] = "instagram"
            else:
                promotion["promoPlatform"] = "TIKTOK"
        for row in self.source.data["influencer_followers"]:
            row["platform"] = str(row["platform"]).lower()

        data = build_report_data(self.source, "BBAG08", self.config)
        rows = data["Influencers-wise Performance"]

        self.assertEqual(rows[0]["followers"], 11174)
        self.assertEqual(rows[0]["platform"], "Instagram")
        tiktok_row = next(row for row in rows if row["platform"] == "TikTok")
        self.assertEqual(tiktok_row["followers"], 6267)
        self.assertEqual(set(data["Format-wise Performance"]), {"Instagram", "TikTok"})

    def test_story_uses_connected_account_url_but_other_formats_use_job_url(self) -> None:
        story = self.source.data["promotions"][0]
        story["promoFormat"] = "Stories"
        story["connectedAccountLink"] = "https://instagram.com/story_creator"
        story["connectedAccountUserHandle"] = "story_creator"
        reel = self.source.data["promotions"][1]
        reel["connectedAccountLink"] = "https://instagram.com/reel_creator"

        rows = build_report_data(self.source, "BBAG08", self.config)[
            "Influencers-wise Performance"
        ]

        self.assertEqual(rows[0]["profile_url"], "https://instagram.com/story_creator")
        self.assertEqual(rows[0]["creator_username"], "story_creator")
        self.assertEqual(rows[1]["profile_url"], reel["jobUrl"])

    def test_missing_preferred_url_does_not_fall_back_to_another_url_type(self) -> None:
        story = {
            "promoPlatform": "Instagram",
            "promoFormat": "Stories",
            "jobUrl": "https://example.com/story-post",
        }
        reel = {
            "promoPlatform": "Instagram",
            "promoFormat": "Reels",
            "connectedAccountLink": "https://instagram.com/reel_creator",
        }

        self.assertEqual(promotion_report_url(story), "")
        self.assertEqual(promotion_report_url(reel), "")

    def test_tiktok_livestream_uses_connected_account_url(self) -> None:
        promotion = {
            "promoPlatform": "TikTok",
            "promoFormat": "Livestream",
            "jobUrl": "https://tiktok.com/live/submitted-job",
            "connectedAccountLink": "https://tiktok.com/@creator",
        }

        self.assertEqual(
            promotion_report_url(promotion),
            "https://tiktok.com/@creator",
        )

    def test_format_grouping(self) -> None:
        data = build_report_data(self.source, "BBAG08", self.config)
        instagram = data["Format-wise Performance"]["Instagram"]["Reels"]
        tiktok = data["Format-wise Performance"]["TikTok"]["Videos"]
        self.assertEqual(instagram["Content Posted"], 9)
        self.assertEqual(tiktok["Content Posted"], 1)
        self.assertEqual(tiktok["Total Reach"], 185)
        self.assertAlmostEqual(instagram["Engagement Rate By Reach"], 5.19)
        self.assertAlmostEqual(instagram["Engagement Rate By Follower"], 1.28)
        self.assertAlmostEqual(tiktok["Engagement Rate By Reach"], 8.11)
        self.assertAlmostEqual(tiktok["Engagement Rate By Follower"], 0.24)

    def test_platform_breakdown_uses_proper_case_labels(self) -> None:
        for promotion in self.source.data["promotions"]:
            if promotion["promoPlatform"].lower() == "instagram":
                promotion["promoPlatform"] = "iNsTaGrAm"
                promotion["promoFormat"] = "rEeLs"
            else:
                promotion["promoPlatform"] = "tIkToK"
                promotion["promoFormat"] = "vIdEoS"

        breakdown = build_report_data(self.source, "BBAG08", self.config)[
            "Format-wise Performance"
        ]

        self.assertIn("Instagram", breakdown)
        self.assertIn("Reels", breakdown["Instagram"])
        self.assertIn("TikTok", breakdown)
        self.assertIn("Videos", breakdown["TikTok"])

    def test_campaign_overview_formats_two_or_more_values_with_proper_case(self) -> None:
        promotions = self.source.data["promotions"]
        promotions[0]["promoPlatform"] = "instagram"
        promotions[0]["promoFormat"] = "CAROUSELS"
        promotions[1]["promoPlatform"] = "TIKTOK"
        promotions[1]["promoFormat"] = "reels"
        promotions[2]["promoPlatform"] = "youtube"
        promotions[2]["promoFormat"] = "videos"

        overview = build_report_data(self.source, "BBAG08", self.config)["Campaign Overview"]

        self.assertEqual(overview["Platform"], "Instagram, TikTok & YouTube")
        self.assertEqual(overview["Formats"], "Carousel, Reel & Video")
        self.assertEqual(join_display(["Instagram", "TikTok"]), "Instagram & TikTok")

    def test_all_configured_platforms_and_formats_are_supported(self) -> None:
        platforms = ["instagram", "tiktok", "youtube", "facebook", "twitch"]
        formats = [
            "video",
            "reel",
            "image",
            "carousel",
            "livestream",
            "story",
            "checkin",
            "short",
        ]
        for index, promotion in enumerate(self.source.data["promotions"]):
            promotion["promoPlatform"] = platforms[index % len(platforms)]
            promotion["promoFormat"] = formats[index % len(formats)]

        data = build_report_data(self.source, "BBAG08", self.config)

        self.assertEqual(data["Campaign Overview"]["Campaign Type"], "Standard")
        self.assertEqual(
            {name.lower() for name in data["Format-wise Performance"]},
            set(platforms),
        )

    def test_boosted_campaign_budget_split(self) -> None:
        campaign = self.source.data["campaigns"][0]
        campaign["localCurrencyBudget"] = 12000
        campaign["isBoostingOpted"] = True
        campaign["boostingDetails"] = {"localCurrencyBudget": 3500}
        for promotion in self.source.data["promotions"]:
            promotion["type"] = "single"

        data = build_report_data(self.source, "BBAG08", self.config)
        overview = data["Campaign Overview"]

        self.assertEqual(overview["Campaign Type"], "Organic Campaign")
        self.assertEqual(overview["Total Budget"], 15500)
        self.assertEqual(overview["Organic Budget"], 12000)
        self.assertEqual(overview["Boosting Budget"], 3500)
        self.assertEqual(overview["Currency"], "SGD")
        self.assertAlmostEqual(data["Campaign Performance"]["Amount Spent"], 12000)

    def test_standard_campaign_distributes_unallocated_budget_equally(self) -> None:
        campaign = self.source.data["campaigns"][0]
        campaign["localCurrencyBudget"] = 6000

        data = build_report_data(self.source, "BBAG08", self.config)

        self.assertEqual(data["Campaign Overview"]["Total Budget"], 6000)
        self.assertAlmostEqual(data["Campaign Performance"]["Amount Spent"], 6000)
        self.assertAlmostEqual(
            sum(
                metrics["Budget"]
                for platform in data["Format-wise Performance"].values()
                for metrics in platform.values()
            ),
            6000,
        )
        self.assertAlmostEqual(
            data["Format-wise Performance"]["Instagram"]["Reels"]["Budget"],
            5750,
        )
        self.assertAlmostEqual(
            data["Format-wise Performance"]["TikTok"]["Videos"]["Budget"],
            250,
        )

    def test_refunds_reduce_budget_before_spend_reconciliation(self) -> None:
        campaign = self.source.data["campaigns"][0]
        campaign["localCurrencyBudget"] = 6000
        campaign["currencyConversionRate"] = 2
        self.source.data["campaign_payments_history"] = [
            {
                "payment_mode": "refund",
                "campaignReferenceNumber": "BBAG08",
                "usdAmount": -1000,
            },
            {
                "payment_mode": "refund",
                "campaignId": campaign["_id"],
                "usdAmount": -200,
            },
            {
                "payment_mode": "payment",
                "campaignId": campaign["_id"],
                "usdAmount": -999,
            },
            {
                "payment_mode": "refund",
                "campaignReferenceNumber": "OTHER",
                "usdAmount": -500,
            },
        ]

        data = build_report_data(self.source, "BBAG08", self.config)

        self.assertAlmostEqual(data["Campaign Overview"]["Total Budget"], 5400)
        self.assertAlmostEqual(data["Campaign Performance"]["Amount Spent"], 5400)
        self.assertEqual(data["Source Checks"]["refundRecordCount"], 2)
        self.assertAlmostEqual(data["Source Checks"]["refundUsdAmount"], 1200)
        self.assertAlmostEqual(data["Source Checks"]["refundLocalAmount"], 600)
        self.assertAlmostEqual(
            data["Source Checks"]["calculatedSpendBeforeReconciliation"], 2500
        )
        self.assertAlmostEqual(data["Source Checks"]["adjustedCampaignBudget"], 5400)

    def test_tiktok_livestream_does_not_read_or_apply_refunds(self) -> None:
        campaign = self.source.data["campaigns"][0]
        campaign["budget"] = 1000
        for promotion in self.source.data["promotions"]:
            promotion["promoPlatform"] = "TikTok"
            promotion["promoFormat"] = "Livestream"
        with patch.object(
            self.source,
            "get_campaign_refunds",
            side_effect=AssertionError("Livestream must not query refunds"),
        ):
            data = build_report_data(self.source, "BBAG08", self.config)

        self.assertEqual(data["Campaign Overview"]["Campaign Type"], "TikTok Livestream")
        self.assertEqual(data["Campaign Overview"]["Total Budget"], 1000)
        self.assertEqual(data["Source Checks"]["refundRecordCount"], 0)
        self.assertEqual(data["Source Checks"]["refundLocalAmount"], 0)

    def test_calculated_spend_above_budget_is_not_reduced(self) -> None:
        campaign = self.source.data["campaigns"][0]
        campaign["localCurrencyBudget"] = 4000

        data = build_report_data(self.source, "BBAG08", self.config)

        self.assertEqual(data["Campaign Overview"]["Total Budget"], 4000)
        self.assertAlmostEqual(data["Campaign Performance"]["Amount Spent"], 5000)
        self.assertAlmostEqual(
            data["Source Checks"]["spendReconciliationDifference"], 1000
        )

    def test_single_non_boosted_campaign_is_standard(self) -> None:
        campaign = self.source.data["campaigns"][0]
        campaign["isBoostingOpted"] = False
        for promotion in self.source.data["promotions"]:
            promotion["type"] = "single"

        data = build_report_data(self.source, "BBAG08", self.config)

        self.assertEqual(data["Campaign Overview"]["Campaign Type"], "Standard")

    def test_cross_post_and_sub_post_campaign_detection_and_aggregation(self) -> None:
        campaign = self.source.data["campaigns"][0]
        campaign["isBoostingOpted"] = False
        for index, promotion in enumerate(self.source.data["promotions"]):
            promotion["type"] = "cross-post" if index % 2 == 0 else "sub"

        data = build_report_data(self.source, "BBAG08", self.config)
        overview = data["Campaign Overview"]
        post_types = data["Post-type Performance"]

        self.assertEqual(overview["Campaign Type"], "Cross-Posted & Sub post Campaign")
        self.assertEqual(overview["Pieces of Content Display"], "10 (5 Cross-Post, 5 Sub-Post)")
        self.assertEqual(post_types["cross-post"]["Content Posted"], 5)
        self.assertEqual(post_types["sub"]["Content Posted"], 5)
        self.assertEqual(
            post_types["cross-post"]["Total Reach"] + post_types["sub"]["Total Reach"],
            data["Campaign Performance"]["Total Reach"],
        )
        self.assertAlmostEqual(
            post_types["cross-post"]["Engagement Rate By Reach"],
            round(
                post_types["cross-post"]["Total Engagement"]
                / post_types["cross-post"]["Total Reach"]
                * 100,
                2,
            ),
        )
        self.assertAlmostEqual(
            post_types["sub"]["Engagement Rate By Reach"],
            round(
                post_types["sub"]["Total Engagement"] / post_types["sub"]["Total Reach"] * 100,
                2,
            ),
        )

    def test_cross_post_sub_post_takes_precedence_over_boosting_flag(self) -> None:
        campaign = self.source.data["campaigns"][0]
        campaign["isBoostingOpted"] = True
        for index, promotion in enumerate(self.source.data["promotions"]):
            promotion["type"] = "cross-post" if index % 2 == 0 else "sub"

        data = build_report_data(self.source, "BBAG08", self.config)

        self.assertEqual(
            data["Campaign Overview"]["Campaign Type"],
            "Cross-Posted & Sub post Campaign",
        )

    def test_single_parent_takes_precedence_over_cross_post_children(self) -> None:
        campaign = self.source.data["campaigns"][0]
        campaign["isBoostingOpted"] = False
        for index, promotion in enumerate(self.source.data["promotions"]):
            promotion["type"] = ("single", "cross-post", "sub")[index % 3]

        data = build_report_data(self.source, "BBAG08", self.config)

        self.assertEqual(data["Campaign Overview"]["Campaign Type"], "Standard")

    def test_na_stats_are_zero_for_counts_and_excluded_from_rate_averages(self) -> None:
        first_stat = self.source.data["promotional_stats"][0]
        first_stat["engagement"] = "N/A"
        first_stat["engagementRateByFollowers"] = "N/A"
        first_stat["engagementRateByViews"] = "N/A"

        data = build_report_data(self.source, "BBAG08", self.config)

        self.assertEqual(data["Campaign Performance"]["Total Engagement"], 1200)
        first_row = next(
            row
            for row in data["Influencers-wise Performance"]
            if row["jobUrl"] == "https://example.com/post-1"
        )
        self.assertEqual(first_row["engagement"], 0)
        self.assertEqual(first_row["engagementRateByViews"], 0)

    def test_ineligible_status_is_excluded_even_if_source_returns_it(self) -> None:
        rejected = self.source.data["promotions"][0]
        rejected["status"] = "Draft"
        with patch.object(
            self.source,
            "get_promotions",
            return_value=list(self.source.data["promotions"]),
        ):
            data = build_report_data(self.source, "BBAG08", self.config)

        self.assertEqual(data["Campaign Overview"]["Pieces of Content Submitted"], 9)
        self.assertEqual(data["Campaign Performance"]["Total Reach"], 21049)


if __name__ == "__main__":
    unittest.main()
