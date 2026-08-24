# Cross-post and sub-post campaign report contract

## Reference

- File: `C:\Users\Atisfy Labs\Downloads\(SPBI33)-Reali TEA - Pertamina.docx`
- SHA-256: `2fadde2f70a3604a8d1123dc2db5e47e0efc6a9a115341ffbdfb78bb8019a182`
- Size: 543,605 bytes
- Sections: 1
- Pages: unresolved because the required DOCX renderer is unavailable
- Evidence: `.qa/cross_post_style_evidence.json`, section, heading, image, paragraph, table, and package inventories captured during this task

## Page and visual system

- A4 portrait, 8.27 x 11.69 inches.
- Margins: 1 inch on every side.
- Header/footer distance: 0.5 inch.
- Poppins typography with direct formatting, Heading 3 and Heading 4 hierarchy.
- Preserve the bundled standard report template's header, footer, branding, colors, and page furniture.

## Content flow

1. Campaign Report title.
2. Summary callout.
3. Campaign Overview with type-qualified platform labels and a cross/sub content-count split.
4. Campaign-level 2x3 performance KPI grid.
5. Platform Performance Breakdown:
   - Cross-Post 2x2 KPI grid: ERF, ERR, posts, reach.
   - Sub-Post 2x2 KPI grid: ERF, ERR, posts, reach.
6. Evidence-based "Why ... Performed Well" section.
7. Combined Influencers' Performance table with URL, followers, reach, engagement, ERR, and ERF; visible row labels identify Cross-Post or Sub-Post.
8. Metric legend.
9. Performance vs. Benchmarks.
10. Key Takeaways & Insights.
11. Recommendations for the Next Campaign and strategy table.
12. Summary of next steps.
13. Reference & Metrics Definitions.

## Data mapping and classification

- Read the promotion document's `type` field case-insensitively.
- A campaign containing both `type: cross-post` and `type: sub` is classified as `Cross-Posted & Sub post Campaign`.
- `type: single` plus `campaigns.isBoostingOpted: false` is Standard.
- `type: single` plus `campaigns.isBoostingOpted: true` is Organic Campaign.
- TikTok Livestream retains its dedicated higher-priority report path.
- Reach, engagement, ERR, ERF, post count, formats, and platforms are aggregated separately for cross-post and sub-post records.

## Fidelity gates

- Standard, Organic Campaign, and TikTok Livestream outputs must remain unchanged.
- Cross/sub reports must contain both 2x2 post-type KPI blocks and one combined creator table.
- Campaign overview must state each post type's platform and content count.
- Hyperlinks must use current promotion URLs.
- No Reali TEA/Pertamina-specific narrative may be copied into reports generated for other campaigns.
