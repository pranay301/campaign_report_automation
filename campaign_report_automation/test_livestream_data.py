#!/usr/bin/env python
from campaign_report.config import load_config
from campaign_report.data_sources import find_tiktok_livestream_csv
from generate_livestream_report import LivestreamCsvSource
from campaign_report.metrics import build_report_data
from pathlib import Path

ROOT = Path(__file__).resolve().parent
csv_path = find_tiktok_livestream_csv(ROOT)

if csv_path:
    print(f"CSV found: {csv_path}")
    config = load_config(ROOT / "config" / "report_config.json")
    data_source = LivestreamCsvSource(csv_path)
    report_data = build_report_data(data_source, "LIVE-01", config)
    
    print("\n=== GMV Sales & Customer Demographics ===")
    for row in report_data.get("TikTok Influencer GMV Sales & Customer Demographics", []):
        print(f"Creator: {row.get('creator_name')}")
        print(f"Username: {row.get('creator_username')}")
        print(f"Country: {row.get('country')}")
        print(f"Fw %: {row.get('followers_percentage', 0):.2f}%")
        print(f"NFw %: {row.get('non_followers_percentage', 0):.2f}%")
        print(f"Items Sold: {int(row.get('items_sold', 0))}")
        print(f"Avg Price: {row.get('average_selling_price', 0):.2f}")
        print(f"Orders: {int(row.get('customer_order_count', 0))}")
        print(f"GMV: ${int(row.get('total_gmv', 0))}")
        print(f"Cost Per Reach: ${row.get('cost_per_reach', 0):.4f}")
        print(f"Cost Per Engagement: ${row.get('cost_per_engagement', 0):.4f}")
        print("---")
    
    print("\n=== Influencers Performance ===")
    for row in report_data.get("Influencers-wise Performance", []):
        print(f"Creator: {row.get('creator_name')}")
        print(f"Username: {row.get('creator_username')}")
        print(f"Followers: {int(row.get('followers', 0))}")
        print(f"Views: {int(row.get('views', 0))}")
        print(f"Likes: {int(row.get('likes', 0))}")
        print(f"Comments: {int(row.get('comments', 0))}")
        print(f"Shares: {int(row.get('shares', 0))}")
        print(f"Total Engagement: {int(row.get('total_engagement', 0))}")
        print(f"ERR: {row.get('engagement_rate_by_views', 0):.2f}%")
        print(f"ERF: {row.get('engagement_rate_by_followers', 0):.2f}%")
        print("---")
else:
    print("CSV not found")
