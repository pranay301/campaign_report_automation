# Report-to-Data Mapping

Reference inspected: `/Users/pratyushsinha/Documents/notebook/(BBAG08)-TOTO Mid-Year Sale 2026.docx`

## Sections

| Report element | Source data | Formula or rule |
|---|---|---|
| Campaign title | Static label | `Campaign Report` |
| Summary callout | Campaign performance + configured benchmarks | Always includes total reach; the second highlighted KPI is the best-performing of CPR, CPE, average ERR, and average ERF relative to the favorable edge of its benchmark range |
| Campaign Overview | `campaigns`, `campaign_payments_history`, eligible `promotions` | Goal from `campaigns.goal.type`; platforms/formats from eligible promotions; non-livestream total budget is `campaigns.localCurrencyBudget` less matched USD refunds converted with `currencyConversionRate`; unique influencers from distinct `influencerId`; content count from eligible promotions |
| Performance Metrics tiles | Latest `promotional_stats`, eligible `promotions` | Total reach = sum latest `views`; total engagement = sum latest `engagement`; ERR/ERF = average of supplied post-level rates; CPR = spend / reach; CPE = spend / engagement |
| Platform Performance Breakdown | Eligible promotions grouped by `promoPlatform` + `promoFormat` | Same calculations as campaign metrics, grouped by platform and format |
| Why campaign performed well | Promotion `jobTitle`/content descriptions | Deterministic keyword rules in `campaign_report/narratives.py`; no LLM calls |
| Influencers' Performance | Promotions + latest stats + latest followers | One row per eligible promotion: URL, followers, reach/views, engagement, ERR, ERF |
| Metrics legend | Static definitions from sample | Same labels as sample: URL, FW, Reach, Eng, ERR, ERF |
| Performance vs Benchmarks | Calculated campaign metrics + config benchmarks | Benchmarks loaded from `config/report_config.json`; analysis text selected by deterministic comparison rules |
| Key Takeaways & Insights | Campaign metrics + top format | Deterministic rules highlight reach, top format contribution, ERR, and CPR where supported |
| Recommendations | Top format + data-quality needs | Reviewable deterministic defaults in `campaign_report/narratives.py` |
| Summary of next steps | Campaign budget, platform/format mix, creator count, performance, and generation date | Recommends a rule-based budget and creator range; projections discount linear scaling for efficiency retention and apply conservative multiplier caps; the suggested period is months three and four after the generation reference month |
| Reference & Metrics Definitions | Static definitions | Stored in `campaign_report/narratives.py` |

## Definitions Preserved From Notebook/Sample

The notebook and sample use average post-level engagement-rate fields for ERR and ERF. The rendered sample values, 7.93% ERR and 1.18% ERF, match the average of post-level rates, so the generator preserves that definition.

Spend uses the notebook formula:

`spend = earnings / (1 - campaignAtisfyFee) / currencyConversionRate`

For non-livestream campaigns, records in `campaign_payments_history` with `payment_mode: "refund"` are matched by either `campaignReferenceNumber` or `campaignId`. Negative `usdAmount` values are summed by magnitude and converted to local currency using `refund_local = refund_usd / currencyConversionRate`. The converted refund is subtracted from `campaigns.localCurrencyBudget` before reconciliation.

Calculated promotion spend below the adjusted applicable budget is reconciled by distributing the difference equally across eligible promotions. The target is the adjusted total budget for standard/cross-post/sub-post campaigns and the adjusted organic budget for boosted campaigns. Spend above the target is not reduced. TikTok Livestream reports do not query or apply campaign refunds.

## Elements Not Automated

The original notebook used Cohere/OpenAI calls for some insight prose. Those calls were intentionally removed because the request requires transparent, deterministic narrative rules and no hard-coded secrets.

The sample does not contain conventional charts. The generator reproduces the report's KPI tile tables and benchmark tables; no unsupported chart has been invented.
