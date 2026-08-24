import csv
from pathlib import Path

from campaign_report.data_sources import normalize_google_sheet_rows

p = Path(r'd:\Power BI_Python\campaign_report_automation\campaign_report_automation\templates\tiktok_livestream_campaign_data.csv')
rows = list(csv.DictReader(open(p, newline='', encoding='utf-8-sig')))
print('csv_rows', len(rows))
promotions, latest, followers = normalize_google_sheet_rows(rows, 'LIVE-01')
print('promotions', len(promotions))
print('first_status', promotions[0].get('status') if promotions else 'NONE')
print('first_platform', promotions[0].get('promoPlatform') if promotions else 'NONE')
print('first_format', promotions[0].get('promoFormat') if promotions else 'NONE')
print('first_id', promotions[0].get('_id') if promotions else 'NONE')
print('sample_latest', list(latest.items())[:2])
print('sample_followers', list(followers.items())[:2])
