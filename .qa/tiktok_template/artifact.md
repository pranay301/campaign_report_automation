# TikTok livestream report template contract

## Reference

- File: `D:\Power BI_Python\campaign_report_automation\campaign_report_automation\tiktok_livestream_campaign _templete.docx`
- SHA-256: `a83c704bd4801c1358c4cda6cb44c6c0bb850e61df2f06ea98338323296253cb`
- Size: 544,275 bytes
- Sections: 1
- Pages: unresolved because LibreOffice/Word rendering is unavailable in this workspace
- Structural evidence: Python-docx paragraph/table inventory captured during this task

## Page and brand system

- A4 portrait: 7,560,310 x 10,692,130 EMU.
- Margins: 914,400 EMU (1 inch) on all sides.
- Header/footer distance: 457,200 EMU (0.5 inch).
- Preserve `word/header1.xml`, its image relationship, and both source media files.
- Preserve the two floating body drawings that reference `word/media/image2.png`.

## Content flow and editable slots

1. Campaign Report title.
2. Branded Summary callout and Campaign Overview metadata.
3. Performance Metrics 2x3 KPI grid.
4. Platform Performance Breakdown 2x3 KPI grid.
5. Nine evidence-based "Why ... Performed Well" insight pairs.
6. Influencers' Performance table.
7. TikTok Influencer GMV Sales & Customer Demographics table.
8. Two metric-definition lists for the creator tables.
9. Performance vs. Benchmarks table.
10. Six Key Takeaways & Insights.
11. Six "What You Did Best" points.
12. Summary of next steps with reach/engagement projections.
13. Five Reference & Metrics Definitions.

The generator may rewrite the text in these slots and may clone source table rows to fit the creator count. It must preserve page geometry, header, drawings, table cell styling, headings, and section order.

## Data mapping

- Reach = `views`.
- Total engagement = `likes + comments + shares`.
- Live impressions = `live_impression`.
- ERR = per-creator engagement / views x 100, then campaign average.
- ERF = per-creator engagement / followers x 100, then campaign average.
- CPR/CPE = campaign budget divided by total reach/engagement.
- GMV, items sold, SKU orders, age, gender, country, follower/non-follower mix come from the livestream workbook.
- Average livestream duration is optional; display `N/A` when absent rather than inventing a value.

## Fidelity gates

- The reference file must remain byte-for-byte unchanged.
- Output must retain one section, A4 geometry, the source header relationship, both media files, and five tables.
- KPI/table labels and report section order must match the reference.
- Creator hyperlinks must point to the current workbook URLs.
- No source-specific LELE Bakery claims may survive unless supplied by current campaign data.
- Rendering is required when LibreOffice/Word is available; otherwise perform structural package and content checks and disclose the rendering limitation.
