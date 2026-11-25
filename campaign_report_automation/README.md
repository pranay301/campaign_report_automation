# Campaign Report Automation

Generates a validated campaign end report from campaign, promotion, stats, and follower data.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

For MongoDB mode, add these entries to `.env`:

```dotenv
CAMPAIGN_MONGO_URI="mongodb://localhost:27017/"
CAMPAIGN_MONGO_DB="dev_atisfy"
```

To generate campaign-specific insight sections with Google AI Studio, add:

```dotenv
GEMINI_API_KEY="your-google-ai-studio-api-key"
GEMINI_MODEL="gemini-3-flash-preview"
```

The model defaults to `gemini-3-flash-preview`, so `GEMINI_MODEL` is optional.
The API key is sent only in the Gemini API request header and is never written
to a report. When the key is configured, Gemini analyzes all supplied
`jobTitle`/`job_title` values together with campaign performance and generates:

- 6 points for **Why the Campaign Performed Well**
- 6 points for **Key Takeaways & Insights**
- 5 one-line points for **What You Did Best**
- 5 rows for **Recommendations for the Next Campaign**

TikTok Livestream uses the first three AI-generated sections but does not add a
recommendation table. The unified runner requires successful Gemini narrative
generation by default. Use `--allow-ai-fallback` to continue with deterministic
narratives when Gemini is unavailable, or `--no-ai-narratives` to disable
Gemini explicitly.

## Example With Fixture Data

```bash
python generate_report.py \
  --campaign-id BBAG08 \
  --fixture-data data/sample_campaign_fixture.json
```

## Example With MongoDB

```bash
python generate_report.py --campaign-id BBAG08
```

If `--output-dir` is omitted, reports are saved in
`D:\campaign_report_automation\reports` for all campaign types, including the
standalone livestream generator. Use `--output-dir` to override this destination
for a specific run. The filename format is:

```text
(<CAMPAIGN-REFERENCE>)_(<campaign-type>)_<campaigns.name>_<generated-date>_<generated-time>.docx
```

For example: `(BBAG08)_(standard)_toto_mid_year_sale_2026_2026-08-20_15-42-08.docx`. PDF exports use
the same filename stem.

The standalone livestream script accepts a campaign reference matching the input
sheet (defaults to `LIVE-01` for the bundled sample):

```bash
python generate_livestream_report.py --campaign-id YOUR_REFERENCE
```

It reads `templates/tiktok_livestream_campaign_data_source_format.xlsx` and uses standalone
campaign metadata. Use `generate_report.py` to load the campaign name and other
metadata from MongoDB. An optional positional DOCX path overrides the standalone
output destination.

## Unified Interactive Runner

Run one command for every campaign type:

```bash
python generate_report.py
```

On Windows, you can also double-click `run_campaign_report.bat`.

Enter the campaign reference number when prompted. The runner looks up the
campaign and automatically selects Standard, Organic/Boosted, Cross-Posted &
Sub-post, or TikTok Livestream. Standard, boosted, and cross-post/sub-post
reports are generated immediately.

For a TikTok Livestream campaign, the runner displays the workbook path and
asks you to update its `data` sheet. Make sure `campaign_reference` matches the
reference number you entered, save and close the workbook, then press Enter to
generate the report. You can choose a workbook explicitly with:

```bash
python generate_report.py --livestream-sheet "path/to/livestream_data.xlsx"
```

Use `--yes` only for automation after the workbook has already been updated.

## Out-of-Platform Promotions

For every campaign except TikTok Livestream, the interactive runner asks:

```text
Is there any out-of-platform promotion? [Yes/No]:
```

- `No` generates the report from database data only.
- `Yes` displays the template location and required fields, then waits for the
  workbook to be updated. Rows from the workbook are merged with database data
  before campaign classification, validation, and report generation.

Template filename and location:

```text
D:\Power BI_Python\campaign_report_automation\campaign_report_automation\templates\out_of_platform_promotions_template.xlsx
```

Use the `data` worksheet and add one row per promotion. These columns are
required:

| Field | Description |
| --- | --- |
| `campaign_reference` | Campaign reference entered in the runner; must match exactly |
| `promo_format` | Video, Reel, Image, Carousel, Livestream, Story, Checkin, or Short |
| `promotion_type` | `single`, `cross-post`, or `sub` |
| `earnings` | Creator cost/spend as a non-negative number |
| `job_title` | Promotion/content title |
| `job_url` | Public URL of the published content |
| `followers` | Creator follower count at collection time |
| `views` | Reach/view count |
| `engagement` | Total engagement count |
| `engagement_rate_by_followers` | Percentage value, for example `2.5` for 2.5% |
| `engagement_rate_by_views` | Percentage value, for example `8.4` for 8.4% |

For every imported row, the generator sets `status` to `Payment Success`,
infers the platform from `job_url`, and creates stable promotion and influencer
identifiers when none are supplied. Instagram, TikTok, YouTube, Facebook, and
Twitch content URLs are supported. Promotional impact defaults to zero and the
collection date remains blank. An influencer can submit only one job per format;
each platform/format row remains a separate promotion and contributes to overall
campaign performance.

For a Google Sheet, download/export the completed sheet as XLSX or CSV and run:

```bash
python generate_report.py --campaign-id BBAG08 --out-of-platform-sheet "path/to/export.xlsx"
```

For unattended database-only generation, use `--no-out-of-platform`.

## Template Files

All report templates and manually maintained input sheets are stored in the
project's `templates` folder:

```text
campaign_report_automation/templates/
```

- `templet_for_Campaing_report.docx` — standard, organic, and cross/sub report template
- `tiktok_livestream_campaign _templete.docx` — TikTok livestream report template
- `tiktok_livestream_campaign_data_source_format.xlsx` — TikTok livestream input workbook
- `tiktok_livestream_campaign_data.csv` — TikTok livestream CSV fallback data
- `out_of_platform_promotions_template.xlsx` — out-of-platform promotion input workbook

## TikTok Livestream Google Sheet Fallback

When a campaign lookup hits a `promo_sets` document where:

- `platform` equals `TikTok`
- `promoFormat` equals `Livestream`

and the campaign data is not present in the normal Mongo/fixture promotion tables, the report generator will read the Google Sheet instead.

Set one of these environment variables before running the report:

```bash
export CAMPAIGN_GOOGLE_SHEET_PATH="/path/to/tiktok_livestream_campaign.csv"
```

The sheet must include one row per livestream promotion, and the required columns are:

| Column | Example | Notes |
| --- | --- | --- |
| `campaignId` | `cmp_live_01` | Must match the input campaign reference / campaign ID |
| `promotionId` | `promo_live_01` | Unique promotion ID used as the stat key |
| `status` | `Payment Success` | Must match configured eligible statuses |
| `influencerId` | `inf_101` | Influencer identifier |
| `promoPlatform` | `TikTok` | Must be `TikTok` |
| `promoFormat` | `Livestream` | Must be `Livestream` |
| `earnings` | `2500` | Monetary value used for spend calculation |
| `jobTitle` | `Live stream demo` | Optional but helpful for output |
| `jobUrl` | `https://example.com/live/1` | Optional link to the content |
| `views` | `9876` | Reach for the promotion |
| `engagement` | `634` | Total engagement count |
| `engagementRateByViews` | `6.42` | ERR (% or decimal accepted by code) |
| `engagementRateByFollowers` | `2.11` | ERF (% or decimal accepted by code) |
| `promotionalImpactScore` | `41` | Impact score used in aggregation |
| `followers` | `30100` | Influencer follower count for the platform |

CSV/JSON rows are normalized automatically, so both plain CSV and JSON row lists are accepted.

## Outputs

Files are named:

`campaign_end_report_<campaign_name>_<end_date>.docx`

The CLI also exports a PDF when LibreOffice/`soffice` is available.

## Report Types

The generator selects the report type from campaign and promotion data:

- **Standard campaign:** generated by `generate_report.py` with the standard campaign title and overview.
- **TikTok livestream campaign:** uses the dedicated livestream template and livestream commerce metrics.
- **Organic campaign with boosting:** when `campaigns.isBoostingOpted` is `true`, `generate_report.py` creates an **Organic Campaign Report**. Its organic budget is `campaigns.localCurrencyBudget`, its boosting budget is `boostingDetails.localCurrencyBudget`, and its total budget is the sum of both values. Organic amount-spent, Cost Per Reach, Cost Per Engagement, and promotion/platform reconciliation use only the organic budget. The report also states that boosting performance will be shared separately after boosting is complete.
- **Cross-post and sub-post campaign:** when promotion records contain both `type: "cross-post"` and `type: "sub"`, `generate_report.py` creates a **Cross-Posted & Sub post Campaign** report. It separates post-type performance into Cross-Post and Sub-Post KPI blocks and labels both types in the combined creator table.

For explicit single-post records, `type: "single"` with
`isBoostingOpted: false` remains Standard, while `type: "single"` with
`isBoostingOpted: true` selects the Organic Campaign report.

For non-livestream campaigns, the report uses `campaigns.localCurrencyBudget` as the total budget. If promotion spend calculated from earnings is below the applicable budget, the difference is distributed equally across all eligible promotions. Standard, cross-post, and sub-post campaigns reconcile to the total budget; boosted organic campaigns reconcile to the organic budget. Calculated spend above the applicable budget is retained.

For boosted campaigns, `campaigns.localCurrencyBudget`, `campaigns.currencyCode`, and
`boostingDetails.localCurrencyBudget` are required. Both budget values must be
non-negative. The boosting budget is added to the organic budget in the total.

For every report type, only promotions whose `status` matches one of the
configured `promotion_statuses` values are used. This filtering happens before
campaign classification, validation, metric aggregation, and report creation.

## Validation

The generator fails clearly when essential data is missing or unsafe:

- campaign not found
- no eligible promotions
- duplicate promotion records
- missing required fields
- missing latest stats for a promotion
- invalid date range
- unsupported platform
- invalid fee or currency conversion rate
- malformed or negative numeric values
- zero reach or zero engagement

Supported platforms are Instagram, TikTok, YouTube, Facebook, and Twitch.
Supported content formats are Video, Reel, Image, Carousel, Livestream, Story,
Checkin, and Short. Matching is case-insensitive, and common plural spellings
such as `Videos`, `Reels`, `Stories`, and `Shorts` are accepted.

## Tests

```bash
python -m unittest discover -s tests
```

## Assumptions

- Eligible promotion statuses are configured in `config/report_config.json`.
- ERR and ERF use the sample/notebook behavior: average of post-level supplied rates.
- `views` is the report's `Reach` field.
- MongoDB collection names match the notebook: `campaigns`, `promotions`, `promotional_stats`, and `influencer_followers`.
- Narrative and recommendation text is deterministic and rule-based, not AI-generated.
- Next-campaign projections are configurable planning assumptions, not guaranteed forecasts.

### Maintained livestream workbook

Both runners default to
`D:\campaign_report_automation\campaign_report_automation\templates\tiktok_livestream_campaign_data_source_format.xlsx`.
Update and save this same workbook for each campaign. In `data`, use the campaign
reference for that run and fill `job_title` with the actual content description
for each promotion. Update `campaign_budget` for the new campaign. The standalone
runner stops if this workbook is missing instead of using an older CSV.
The unified runner still supports an explicit `--livestream-sheet` override.
