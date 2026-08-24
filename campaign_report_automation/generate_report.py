from __future__ import annotations

import argparse
import logging
import os
from datetime import datetime
from pathlib import Path

from campaign_report.config import load_config
from campaign_report.data_sources import (
    FixtureDataSource,
    MergedDataSource,
    MongoDataSource,
    OUT_OF_PLATFORM_FIELDS,
    load_google_sheet_rows,
)
from campaign_report.environment import load_dotenv
from campaign_report.formatting import slugify
from campaign_report.metrics import (
    build_report_data,
    classify_campaign_type,
    filter_promotions_by_status,
)
from campaign_report.report_docx import export_pdf, generate_docx
from campaign_report.validation import ValidationError
from generate_livestream_report import LivestreamExcelSource, find_tiktok_livestream_excel


DEFAULT_REPORTS_DIR = Path(__file__).resolve().parents[1] / "reports"
OUT_OF_PLATFORM_TEMPLATE = (
    Path(__file__).resolve().parent / "templates" / "out_of_platform_promotions_template.xlsx"
)
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Detect the campaign type and generate the correct campaign end report."
    )
    parser.add_argument(
        "--campaign-id",
        help="Campaign reference number or campaign _id. If omitted, you will be prompted.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_REPORTS_DIR),
        help=f"Directory for generated reports (default: {DEFAULT_REPORTS_DIR}).",
    )
    parser.add_argument("--fixture-data", help="JSON fixture path. If omitted, MongoDB is used.")
    parser.add_argument("--template", help="Optional standard DOCX template path.")
    parser.add_argument("--config", help="Path to report_config.json.")
    parser.add_argument("--start-date", help="Optional reporting start date, YYYY-MM-DD.")
    parser.add_argument("--end-date", help="Optional reporting end date, YYYY-MM-DD.")
    parser.add_argument(
        "--mongo-uri",
        help="MongoDB URI. Defaults to CAMPAIGN_MONGO_URI or mongodb://localhost:27017/.",
    )
    parser.add_argument(
        "--mongo-db",
        help="MongoDB database. Defaults to CAMPAIGN_MONGO_DB or dev_atisfy.",
    )
    parser.add_argument(
        "--livestream-sheet",
        help="Path to the updated TikTok livestream XLSX workbook.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip livestream sheet confirmation for automated runs.",
    )
    ai_narratives = parser.add_mutually_exclusive_group()
    ai_narratives.add_argument(
        "--no-ai-narratives",
        action="store_true",
        help="Use deterministic narrative rules even when GEMINI_API_KEY is configured.",
    )
    ai_narratives.add_argument(
        "--allow-ai-fallback",
        action="store_true",
        help="Use deterministic narratives if Gemini is unavailable instead of stopping.",
    )
    out_of_platform = parser.add_mutually_exclusive_group()
    out_of_platform.add_argument(
        "--out-of-platform-sheet",
        help="XLSX/CSV exported from Google Sheets; implies Yes without prompting.",
    )
    out_of_platform.add_argument(
        "--no-out-of-platform",
        action="store_true",
        help="Use database data only without asking the out-of-platform question.",
    )
    parser.add_argument("--no-pdf", action="store_true", help="Skip PDF export.")
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    return parser.parse_args()


def detect_report_type(data_source, campaign: dict, config) -> str:
    """Detect livestream from promo_sets, then apply promotion/campaign rules."""
    campaign_object_id = campaign.get("_id")
    livestream_detector = getattr(data_source, "is_tiktok_livestream_campaign", None)
    if callable(livestream_detector) and livestream_detector(campaign_object_id):
        return "TikTok Livestream"
    promotions = filter_promotions_by_status(
        data_source.get_promotions(campaign_object_id, config.promotion_statuses),
        config.promotion_statuses,
    )
    return classify_campaign_type(campaign, promotions)


def confirm_livestream_sheet(sheet_path: Path, campaign_id: str) -> bool:
    print("\nTikTok Livestream campaign detected.")
    print("Update the TikTok livestream workbook before generating the report:")
    print(f"  {sheet_path.resolve()}")
    print(f"The data sheet campaign_reference must match: {campaign_id}")
    print("Save and close the workbook after updating it.")
    response = input("Press Enter when ready, or type CANCEL to stop: ").strip()
    return response.lower() not in {"cancel", "c", "no", "n"}


def ask_out_of_platform_promotions() -> bool:
    while True:
        response = input("Is there any out-of-platform promotion? [Yes/No]: ").strip().lower()
        if response in {"yes", "y"}:
            return True
        if response in {"no", "n"}:
            return False
        print("Please enter Yes or No.")


def confirm_out_of_platform_sheet(sheet_path: Path, campaign_id: str) -> bool:
    print("\nUpdate the out-of-platform promotion template before continuing:")
    print(f"  {sheet_path.resolve()}")
    print(f"Set campaign_reference to: {campaign_id}")
    print("Required columns:")
    print("  " + ", ".join(OUT_OF_PLATFORM_FIELDS))
    print("Add one row per promotion, then save and close the workbook.")
    response = input("Press Enter when ready, or type CANCEL to stop: ").strip()
    return response.lower() not in {"cancel", "c", "no", "n"}


def build_report_filename(
    campaign_reference: str,
    campaign_type: str,
    campaign_name: str,
    generated_at: datetime | None = None,
) -> str:
    """Return (reference)_(type)_name_generation-date-and-time.docx."""
    generated_at = generated_at or datetime.now()
    return (
        f"({slugify(campaign_reference).upper()})_({slugify(campaign_type)})_"
        f"{slugify(campaign_name)}_{generated_at.strftime('%Y-%m-%d_%H-%M-%S')}.docx"
    )


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=args.log_level, format="%(levelname)s %(message)s")
    project_root = Path(__file__).resolve().parent
    load_dotenv(project_root / ".env")
    config = load_config(args.config)

    campaign_id = args.campaign_id
    if not campaign_id:
        campaign_id = input("Enter campaign reference number: ").strip()
        if not campaign_id:
            logging.error("Campaign reference number is required.")
            return 2

    try:
        if args.fixture_data:
            data_source = FixtureDataSource(args.fixture_data)
        else:
            mongo_uri = (
                args.mongo_uri
                or os.environ.get("CAMPAIGN_MONGO_URI")
                or "mongodb://localhost:27017/"
            )
            mongo_db = args.mongo_db or os.environ.get("CAMPAIGN_MONGO_DB") or "dev_atisfy"
            data_source = MongoDataSource(mongo_uri, mongo_db)

        campaign = data_source.get_campaign(campaign_id)
        if campaign is None:
            logging.error("Campaign not found for reference: %s", campaign_id)
            return 2

        report_type = detect_report_type(data_source, campaign, config)
        logging.info("Detected campaign type: %s", report_type)

        if report_type == "TikTok Livestream":
            sheet_path = (
                Path(args.livestream_sheet)
                if args.livestream_sheet
                else find_tiktok_livestream_excel(project_root)
            )
            if sheet_path is None or not sheet_path.exists():
                logging.error(
                    "TikTok livestream workbook not found. Supply it with --livestream-sheet PATH."
                )
                return 2
            if not args.yes and not confirm_livestream_sheet(sheet_path, campaign_id):
                logging.info("Report generation cancelled. No report was created.")
                return 0
            data_source = LivestreamExcelSource(
                sheet_path,
                campaign=campaign,
                campaign_reference=campaign_id,
            )
        else:
            has_out_of_platform = bool(args.out_of_platform_sheet)
            if not args.out_of_platform_sheet and not args.no_out_of_platform:
                has_out_of_platform = ask_out_of_platform_promotions()

            if has_out_of_platform:
                sheet_path = (
                    Path(args.out_of_platform_sheet)
                    if args.out_of_platform_sheet
                    else OUT_OF_PLATFORM_TEMPLATE
                )
                if not sheet_path.exists():
                    logging.error("Out-of-platform template not found: %s", sheet_path.resolve())
                    return 2
                if not args.out_of_platform_sheet and not confirm_out_of_platform_sheet(
                    sheet_path, campaign_id
                ):
                    logging.info("Report generation cancelled. No report was created.")
                    return 0
                rows = load_google_sheet_rows(sheet_path)
                data_source = MergedDataSource(
                    data_source,
                    rows,
                    campaign_id,
                    campaign.get("_id"),
                )
                report_type = detect_report_type(data_source, campaign, config)
                logging.info("Campaign type after spreadsheet merge: %s", report_type)

        report_data = build_report_data(
            data_source,
            campaign_id,
            config,
            args.start_date,
            args.end_date,
        )
    except ValidationError as exc:
        logging.error("Data validation failed: %s", exc)
        return 2
    except (FileNotFoundError, OSError, ValueError, RuntimeError) as exc:
        logging.error("Report setup failed: %s", exc)
        return 2
    except Exception as exc:
        if exc.__class__.__module__.startswith("pymongo"):
            if getattr(exc, "code", None) == 13:
                logging.error(
                    "MongoDB connected, but the configured user is not authorized to read "
                    "database '%s'. Check CAMPAIGN_MONGO_DB, the URI authSource, and the "
                    "user's read permission for that database.",
                    mongo_db,
                )
            else:
                logging.error("MongoDB connection or query failed: %s", exc)
            return 2
        raise

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    campaign_name = str(campaign.get("name") or campaign_id)
    campaign_reference = str(campaign.get("referenceNumber") or campaign_id)
    docx_path = output_dir / build_report_filename(
        campaign_reference, report_type, campaign_name
    )

    try:
        generate_docx(
            report_data,
            config,
            docx_path,
            args.template,
            use_ai_narratives=not args.no_ai_narratives,
            require_ai_narratives=(
                not args.no_ai_narratives and not args.allow_ai_fallback
            ),
        )
        logging.info("DOCX report written to %s", docx_path.resolve())
        if not args.no_pdf:
            pdf_path = export_pdf(docx_path, output_dir)
            if pdf_path:
                logging.info("PDF report written to %s", pdf_path.resolve())
            else:
                logging.warning("PDF export skipped because LibreOffice/soffice was not available.")
    except (FileNotFoundError, OSError, ValueError, RuntimeError) as exc:
        logging.error("Report generation failed: %s", exc)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
