# Run Summary

## Example Generated

Command:

```bash
python generate_report.py --campaign-id BBAG08 --fixture-data data/sample_campaign_fixture.json --output-dir reports/ --no-pdf
```

Generated files:

- `reports/campaign_end_report_toto_mid_year_sale_2026_2026-06-30.docx`
- `reports/campaign_end_report_toto_mid_year_sale_2026_2026-06-30.pdf`

The PDF was produced through the document render QA path after the CLI's direct LibreOffice conversion was unavailable in this shell environment.

## Tests

Command:

```bash
PYTHONPATH=. python -m unittest discover -s tests
```

Result:

```text
Ran 6 tests in 0.069s
OK
```

Covered:

- campaign metric calculations
- platform/format grouping
- empty dataset validation
- missing stats validation
- invalid date range validation
- DOCX report generation

## Visual QA

The generated DOCX was rendered to PNG pages and inspected. The first render exposed an awkward benchmark-table split and URL-sort issue in the influencer table. Those were corrected by starting benchmark analysis on a fresh page and preserving source row order. The second render passed visual inspection for clipping, overlap, table readability, and obvious spacing defects.

## Assumptions

- The analyst can provide a campaign reference number.
- In MongoDB mode, credentials are supplied through environment variables rather than hard-coded in code.
- Eligible promotion statuses, benchmarks, thresholds, and scaling assumptions are report configuration, not code constants.
- The sample report's ERR/ERF behavior is authoritative: average supplied post-level rates, not recalculated ratios from aggregate totals.
- `views` is the source field behind the report's `Reach` label.

## Not Automated

- The original notebook's Cohere/OpenAI narrative calls were not retained because they used hard-coded secrets and were not deterministic.
- The sample does not contain conventional charts, so no unsupported chart was invented. KPI blocks and benchmark tables are generated.
- Pixel-perfect branded header/footer artwork was approximated with Word-native header/footer styling so the generator remains portable.

## Estimated Analyst Effort

After setup, a repeat report should require about 5-10 minutes: confirm the campaign ID, run the command, and review the validation output/report. Manual copying of metrics, recreating tables, and formatting the report should no longer be required.
