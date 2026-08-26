from __future__ import annotations

import unittest
from json import dumps
from unittest.mock import patch

from campaign_report.ai_narratives import (
    GeminiNarrativeGenerator,
    NarrativeGenerationError,
    validate_narrative_result,
)
from campaign_report.config import load_config
from campaign_report.data_sources import FixtureDataSource
from campaign_report.metrics import build_report_data
from campaign_report.narratives import build_narratives

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def generated_payload(include_recommendations: bool = True) -> dict:
    return {
        "why_performed_well": [
            {"heading": f"Creative Theme {index}", "body": f"Evidence {index}."}
            for index in range(1, 7)
        ],
        "key_takeaways": [
            {"heading": f"Performance Insight {index}", "body": f"Metric evidence {index}."}
            for index in range(1, 7)
        ],
        "what_you_did_best": [f"Creator strength {index}." for index in range(1, 6)],
        "recommendations": (
            [
                {
                    "strategy_pillar": f"Pillar {index}",
                    "recommendation": f"Action {index}.",
                    "reasoning": f"Reason {index}.",
                }
                for index in range(1, 6)
            ]
            if include_recommendations
            else []
        ),
    }


class FakeGenerator:
    def __init__(self, payload: dict):
        self.payload = payload

    def generate(self, report_data):
        return self.payload


class FakeHttpResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return dumps(self.payload).encode("utf-8")


class AiNarrativesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config(ROOT / "config" / "report_config.json")
        source = FixtureDataSource(ROOT / "data" / "sample_campaign_fixture.json")
        self.report_data = build_report_data(source, "BBAG08", self.config)

    def test_structured_ai_output_replaces_all_requested_sections(self) -> None:
        narratives = build_narratives(
            self.report_data,
            self.config,
            narrative_generator=FakeGenerator(generated_payload()),
        )

        self.assertEqual(narratives["narrative_source"], "gemini")
        self.assertEqual(len(narratives["why_performed_well"]), 6)
        self.assertEqual(len(narratives["key_takeaways"]), 6)
        self.assertEqual(len(narratives["recommendations"]["what_worked"]), 5)
        self.assertEqual(len(narratives["recommendations"]["table"]), 5)

    def test_livestream_schema_requires_no_recommendation_rows(self) -> None:
        result = validate_narrative_result(
            generated_payload(include_recommendations=False),
            include_recommendations=False,
        )
        self.assertEqual(result["recommendations"], [])

    def test_invalid_section_count_is_rejected(self) -> None:
        payload = generated_payload()
        payload["what_you_did_best"].pop()
        with self.assertRaisesRegex(NarrativeGenerationError, "exactly 5"):
            validate_narrative_result(payload, include_recommendations=True)

    def test_gemini_client_uses_structured_json_api(self) -> None:
        generated = generated_payload()
        api_response = {
            "candidates": [
                {"content": {"parts": [{"text": dumps(generated)}]}}
            ]
        }
        with patch(
            "campaign_report.ai_narratives.urlopen",
            return_value=FakeHttpResponse(api_response),
        ) as mocked_urlopen:
            result = GeminiNarrativeGenerator(
                api_key="test-key",
                model="gemini-3-flash-preview",
            ).generate(self.report_data)

        request = mocked_urlopen.call_args.args[0]
        request_payload = request.data.decode("utf-8")
        self.assertIn("gemini-3-flash-preview:generateContent", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "test-key")
        self.assertIn('"responseMimeType": "application/json"', request_payload)
        self.assertIn(self.report_data["Format-wise Performance"]["Instagram"]["Reels"]["Job Titles"][0], request_payload)
        self.assertIn(
            "Select only the six strongest, most relevant drivers genuinely supported",
            request_payload,
        )
        self.assertIn(
            "Do not use campaign metrics as evidence for this section",
            request_payload,
        )
        self.assertIn(
            "do not invent results, audience reactions, demographics",
            request_payload,
        )
        self.assertIn(
            "Do not state that a content factor definitely caused campaign performance",
            request_payload,
        )
        self.assertIn(
            "Do not mention job titles, input data, or the analysis process",
            request_payload,
        )
        self.assertIn(
            "Use the supplied job titles, campaign_performance, and format_performance",
            request_payload,
        )
        self.assertIn(
            "Start each point with a concise strength label followed by a colon",
            request_payload,
        )
        self.assertIn(
            "Content Hooks, Storytelling, Product Demonstration, Engagement / CTA",
            request_payload,
        )
        self.assertIn(
            "based completely and exclusively on signals visible in the supplied job titles",
            request_payload,
        )
        self.assertIn(
            "reporting_currency is the authoritative currency code",
            request_payload,
        )
        self.assertIn(
            "Never substitute a currency symbol, use a different currency code, or convert",
            request_payload,
        )
        self.assertIn(
            f'\\"reporting_currency\\": \\"{self.report_data["Campaign Overview"]["Currency"]}\\"',
            request_payload,
        )
        self.assertEqual(result["what_you_did_best"], generated["what_you_did_best"])


if __name__ == "__main__":
    unittest.main()
