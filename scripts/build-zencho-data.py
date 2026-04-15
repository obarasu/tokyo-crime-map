#!/usr/bin/env python3
"""
警視庁 前兆事案認知情報CSV → 月別GeoJSON
R6.csv, R7.csv, R8.x.csv を結合（月ごとに最良ソースを選択）し、
町丁目GeoJSONにマッピング
"""
import csv
import json
import os
import re
from collections import defaultdict, Counter

DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'data')
ZENCHO_DIR = os.path.join(DATA_DIR, 'zencho')
GEO_IN = os.path.join(DATA_DIR, '..', 'public', 'data', 'tokyo23_crime.geojson')
OUTPUT = os.path.join(DATA_DIR, '..', 'public', 'data', 'tokyo23_zencho.geojson')

WARDS_23 = [
    '千代田区','中央区','港区','新宿区','文京区','台東区','墨田区','江東区',
    '品川区','目黒区','大田区','世田谷区','渋谷区','中野区','杉並区','豊島区',
    '北区','荒川区','板橋区','練馬区','足立区','葛飾区','江戸川区'
]

CATEGORY_MAP = {
    '声掛け事案': 'koekake',
    '露出': 'roshutsu',
    '痴漢': 'chikan',
    'つきまとい事案': 'tsukimatoi',
    '盗撮': 'tosatsu',
    '卑わいな言動': 'hiwai',
    '不審者': 'fushinsha',
    'その他': 'other',
}

CATEGORY_LABELS = {
    'koekake': '声掛け事案',
    'roshutsu': '露出',
    'chikan': '痴漢',
    'tsukimatoi': 'つきまとい',
    'tosatsu': '盗撮',
    'hiwai': '卑わいな言動',
    'fushinsha': '不審者',
    'other': 'その他',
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

def parse_month(month_str):
    """'2025年1月' → '2025-01'"""
    m = re.match(r'(\d{4})年(\d{1,2})月', month_str)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}"
    return None

def load_csv(filepath):
    """Load CSV and return list of records"""
    records = []
    with open(filepath, encoding='shift_jis') as f:
        reader = csv.reader(f)
        header = next(reader)
        for row in reader:
            if len(row) < 6:
                continue
            ward = row[4]
            if ward not in WARDS_23:
                continue
            month = parse_month(row[1])
            if not month:
                continue
            cat = CATEGORY_MAP.get(row[0], 'other')
            full_name = ward + row[5]
            records.append({
                'month': month,
                'ward': ward,
                'norm_name': normalize(full_name),
                'category': cat,
            })
    return records

def main():
    print("=== 前兆事案認知情報 月別集計（重複排除版） ===")

    # Load all files
    file_records = {}
    csv_files = ['R6.csv', 'R7.csv', 'R8.1.csv', 'R8.2.csv']
    for fname in csv_files:
        filepath = os.path.join(ZENCHO_DIR, fname)
        if os.path.exists(filepath):
            recs = load_csv(filepath)
            file_records[fname] = recs
            print(f"  {fname}: {len(recs)} records")

    # For each month, determine best source (file with most records for that month)
    month_file_counts = defaultdict(lambda: Counter())
    for fname, recs in file_records.items():
        for r in recs:
            month_file_counts[r['month']][fname] += 1

    # Select best source per month
    best_source = {}
    for month in sorted(month_file_counts.keys()):
        best_file = month_file_counts[month].most_common(1)[0]
        best_source[month] = best_file[0]

    print(f"\n月別ベストソース:")
    for month in sorted(best_source.keys()):
        counts = month_file_counts[month]
        best = best_source[month]
        print(f"  {month}: {best} ({counts[best]}件)")

    # Build deduplicated records: for each month, use only the best source
    records = []
    for fname, recs in file_records.items():
        for r in recs:
            if best_source.get(r['month']) == fname:
                records.append(r)

    print(f"\n総レコード数（重複排除後）: {len(records)}")

    # Filter to meaningful range (2024-01 onwards, where data is substantial)
    all_months = sorted(set(r['month'] for r in records))
    # Find first month with > 100 records
    month_counts = Counter(r['month'] for r in records)
    start_month = None
    for m in all_months:
        if month_counts[m] >= 100:
            start_month = m
            break
    if not start_month:
        start_month = '2024-01'

    all_months = [m for m in all_months if m >= start_month]
    records = [r for r in records if r['month'] >= start_month]

    print(f"期間: {all_months[0]} 〜 {all_months[-1]} ({len(all_months)}ヶ月)")
    print(f"対象レコード: {len(records)}")

    # Category stats
    cat_counts = Counter(r['category'] for r in records)
    print("\n事案種別:")
    for cat, count in cat_counts.most_common():
        print(f"  {CATEGORY_LABELS.get(cat, cat)}: {count}")

    # Aggregate
    town_data = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for r in records:
        town_data[r['norm_name']][r['month']][r['category']] += 1
        town_data[r['norm_name']][r['month']]['total'] += 1

    print(f"\n町丁目数: {len(town_data)}")

    # Load base GeoJSON
    with open(GEO_IN) as f:
        geo = json.load(f)

    geo_names = set()
    for feat in geo['features']:
        geo_names.add(normalize(feat['properties']['full_name']))

    # Build output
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
            monthly = {}
            for m in all_months:
                if m in town_data[norm_name]:
                    monthly[m] = dict(town_data[norm_name][m])
            new_feat['properties']['monthly'] = monthly
        else:
            new_feat['properties']['monthly'] = {}
        out_features.append(new_feat)

    print(f"マッチ: {matched} / {len(town_data)}")

    unmatched = [n for n in town_data if n not in geo_names]
    if unmatched:
        print(f"未マッチ ({len(unmatched)}件、先頭5):")
        for n in sorted(unmatched)[:5]:
            print(f"  {n}")

    out_geo = {
        'type': 'FeatureCollection',
        'metadata': {
            'months': all_months,
            'categories': CATEGORY_LABELS,
            'source': '警視庁 前兆事案認知情報',
        },
        'features': out_features,
    }

    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, 'w', encoding='utf-8') as f:
        json.dump(out_geo, f, ensure_ascii=False, separators=(',', ':'))

    size = os.path.getsize(OUTPUT)
    print(f"\n出力: {OUTPUT}")
    print(f"サイズ: {size / 1024 / 1024:.1f} MB")

    # Monthly distribution
    print(f"\n月別件数:")
    for m in all_months:
        print(f"  {m}: {month_counts[m]}件")

if __name__ == '__main__':
    main()
