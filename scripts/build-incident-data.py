#!/usr/bin/env python3
"""
メールけいしちょうCSVから犯罪事案データを抽出し、
週ごとに集計して町丁目GeoJSONに統合する
"""
import csv
import json
import os
import re
from collections import defaultdict
from datetime import datetime, timedelta

DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'data')
MAIL_CSV = os.path.join(DATA_DIR, 'mail_keishicho', 'all_data.csv')
GEO_IN = os.path.join(DATA_DIR, '..', 'public', 'data', 'tokyo23_crime.geojson')
OUTPUT = os.path.join(DATA_DIR, '..', 'public', 'data', 'tokyo23_incidents.geojson')

WARDS_23 = [
    '千代田区','中央区','港区','新宿区','文京区','台東区','墨田区','江東区',
    '品川区','目黒区','大田区','世田谷区','渋谷区','中野区','杉並区','豊島区',
    '北区','荒川区','板橋区','練馬区','足立区','葛飾区','江戸川区'
]

CRIME_CATEGORIES = {
    '声かけ': 'koekake',
    '公然わいせつ': 'waisetsu',
    '強盗': 'goto',
    'ひったくり': 'hittakuri',
    '暴行': 'boukou',
    '盗撮': 'tosatsu',
    '不審者': 'fushinsha',
    '痴漢': 'chikan',
    '通り魔': 'torima',
    'ひき逃げ': 'hikinige',
    '窃盗': 'settou',
    '侵入': 'shinnyuu',
}

def normalize(name):
    num_map = {
        '１':'一','２':'二','３':'三','４':'四','５':'五',
        '６':'六','７':'七','８':'八','９':'九','０':'〇',
        '1':'一','2':'二','3':'三','4':'四','5':'五',
        '6':'六','7':'七','8':'八','9':'九','0':'〇'
    }
    for k, v in num_map.items():
        name = name.replace(k, v)
    name = name.replace('ケ', 'ヶ')
    return name

def extract_address(body):
    pattern = '|'.join(re.escape(w) for w in WARDS_23)
    m = re.search(r'(?:東京都)?((?:' + pattern + r')[^\s、。,（(]+?丁目)', body)
    if m:
        return m.group(1)
    return None

def date_to_week_key(dt):
    """Convert date to ISO week key like '2025-W01'"""
    iso = dt.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"

def week_key_to_label(wk):
    """Convert '2025-W01' to readable date range"""
    parts = wk.split('-W')
    year, week = int(parts[0]), int(parts[1])
    # Monday of that ISO week
    jan4 = datetime(year, 1, 4)
    start = jan4 + timedelta(weeks=week-1, days=-jan4.weekday())
    end = start + timedelta(days=6)
    return f"{start.month}/{start.day}〜{end.month}/{end.day}"

def classify_crime(title):
    for keyword, cat_id in CRIME_CATEGORIES.items():
        if keyword in title:
            return cat_id
    return None

def parse_incident_date(body, date_str):
    """Extract actual incident date from body text, fallback to delivery date"""
    # Try body: 2025年1月1日, 令和７年１月２日, etc.
    m = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日', body)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    # Try 令和
    m = re.search(r'令和(\d{1,2})年(\d{1,2})月(\d{1,2})日', body)
    if not m:
        m = re.search(r'令和([０-９]{1,2})年([０-９]{1,2})月([０-９]{1,2})日', body)
    if m:
        nums = []
        for g in [m.group(1), m.group(2), m.group(3)]:
            zen_to_han = str.maketrans('０１２３４５６７８９', '0123456789')
            nums.append(int(g.translate(zen_to_han)))
        try:
            return datetime(2018 + nums[0], nums[1], nums[2])
        except ValueError:
            pass
    # Fallback to delivery date
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', date_str)
    if m:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None

def main():
    print("=== メールけいしちょう 週別集計 ===")

    # Parse CSV
    incidents = []
    addr_miss = 0
    date_miss = 0

    with open(MAIL_CSV, encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        header = next(reader)
        for row in reader:
            if len(row) < 3:
                continue
            date_str, title, body = row[0], row[1], row[2]

            cat = classify_crime(title)
            if not cat:
                continue

            addr = extract_address(body)
            if not addr:
                addr_miss += 1
                continue

            ward = None
            for w in WARDS_23:
                if addr.startswith(w):
                    ward = w
                    break
            if not ward:
                continue

            dt = parse_incident_date(body, date_str)
            if not dt:
                date_miss += 1
                continue

            wk = date_to_week_key(dt)
            norm_addr = normalize(addr)

            incidents.append({
                'week': wk,
                'date': dt,
                'address': norm_addr,
                'category': cat,
                'ward': ward,
            })

    print(f"犯罪関連レコード: {len(incidents)} 件")
    print(f"住所抽出失敗: {addr_miss} 件")
    print(f"日付抽出失敗: {date_miss} 件")

    # Get all weeks sorted
    all_weeks = sorted(set(inc['week'] for inc in incidents))
    print(f"\n期間: {all_weeks[0]} 〜 {all_weeks[-1]} ({len(all_weeks)}週)")

    # Aggregate: town_data[norm_name][week][category] = count
    town_data = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for inc in incidents:
        town_data[inc['address']][inc['week']][inc['category']] += 1
        town_data[inc['address']][inc['week']]['total'] += 1

    print(f"町丁目数: {len(town_data)}")

    # Load base GeoJSON (just geometry + names, strip crime data to save space)
    print(f"\nGeoJSON読み込み: {GEO_IN}")
    with open(GEO_IN) as f:
        geo = json.load(f)

    # Build output GeoJSON (lightweight - only geometry + incident data)
    out_features = []
    matched = 0
    for feat in geo['features']:
        full_name = feat['properties']['full_name']
        norm_name = normalize(full_name)

        new_feat = {
            'type': 'Feature',
            'geometry': feat['geometry'],
            'properties': {
                'full_name': full_name,
                'ward': feat['properties'].get('ward', ''),
            }
        }

        if norm_name in town_data:
            matched += 1
            weekly = {}
            for wk in all_weeks:
                if wk in town_data[norm_name]:
                    weekly[wk] = dict(town_data[norm_name][wk])
            new_feat['properties']['weekly'] = weekly
        else:
            new_feat['properties']['weekly'] = {}

        out_features.append(new_feat)

    print(f"マッチした町丁目: {matched} / {len(town_data)}")

    out_geo = {
        'type': 'FeatureCollection',
        'metadata': {
            'weeks': all_weeks,
            'week_labels': {wk: week_key_to_label(wk) for wk in all_weeks},
            'categories': {
                'koekake': '声かけ・つきまとい',
                'waisetsu': '公然わいせつ',
                'goto': '強盗',
                'hittakuri': 'ひったくり',
                'boukou': '暴行',
                'tosatsu': '盗撮',
                'fushinsha': '不審者',
                'chikan': '痴漢',
            },
            'source': '警視庁メールけいしちょう（CC BY 4.0）',
        },
        'features': out_features,
    }

    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, 'w', encoding='utf-8') as f:
        json.dump(out_geo, f, ensure_ascii=False, separators=(',', ':'))

    size = os.path.getsize(OUTPUT)
    print(f"\n出力: {OUTPUT}")
    print(f"サイズ: {size / 1024 / 1024:.1f} MB")

    # Show weekly distribution
    weekly_totals = defaultdict(int)
    for inc in incidents:
        weekly_totals[inc['week']] += 1
    print(f"\n週別件数（先頭10週）:")
    for wk in all_weeks[:10]:
        label = week_key_to_label(wk)
        print(f"  {wk} ({label}): {weekly_totals[wk]}件")

if __name__ == '__main__':
    main()
