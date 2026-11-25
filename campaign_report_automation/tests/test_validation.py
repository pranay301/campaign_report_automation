from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from campaign_report.config import load_config
from campaign_report.data_sources import FixtureDataSource
from campaign_report.metrics import build_report_data
from campaign_report.validation import ValidationError

ROOT = Path(__file__).resolve().parents[1]


class ValidationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config(ROOT / "config" / "report_config.json")
        self.fixture_path = ROOT / "data" / "sample_campaign_fixture.json"

    def test_empty_campaign_data_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.json"
            path.write_text(json.dumps({"campaigns": [], "promotions": [], "promotional_stats": [], "influencer_followers": []}))
            source = FixtureDataSource(path)
            with self.assertRaises(ValidationError):
                build_report_data(source, "BBAG08", self.config)

    def test_missing_stats_fails(self) -> None:
        data = json.loads(self.fixture_path.read_text())
        broken = copy.deepcopy(data)
        broken["promotional_stats"] = broken["promotional_stats"][:-1]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text(json.dumps(broken))
            source = FixtureDataSource(path)
            with self.assertRaisesRegex(ValidationError, "Missing latest promotional stats"):
                build_report_data(source, "BBAG08", self.config)

    def test_invalid_date_range_fails(self) -> None:
        source = FixtureDataSource(self.fixture_path)
        with self.assertRaisesRegex(ValidationError, "Invalid date range"):
            build_report_data(source, "BBAG08", self.config, start_date="2026-07-01", end_date="2026-06-01")

    def test_negative_boosting_budget_is_rejected(self) -> None:
        source = FixtureDataSource(self.fixture_path)
        campaign = source.data["campaigns"][0]
        campaign["localCurrencyBudget"] = 1000
        campaign["isBoostingOpted"] = True
        campaign["boostingDetails"] = {"localCurrencyBudget": -1200}

        with self.assertRaisesRegex(ValidationError, "cannot be negative"):
            build_report_data(source, "BBAG08", self.config)

    def test_non_livestream_campaign_requires_local_currency_budget(self) -> None:
        source = FixtureDataSource(self.fixture_path)
        del source.data["campaigns"][0]["localCurrencyBudget"]

        with self.assertRaisesRegex(ValidationError, "campaigns.localCurrencyBudget"):
            build_report_data(source, "BBAG08", self.config)


if __name__ == "__main__":
    unittest.main()
