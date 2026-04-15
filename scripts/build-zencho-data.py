#!/usr/bin/env python3
"""
警視庁 前兆事案認知情報CSV → 月別GeoJSON
R6.csv, R7.csv, R8.x.csv を結合し、町丁目GeoJSONにマッピング
"""
import csv
import json
import os
import re
from collections import defaultdict

DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'data')
ZENCHO_DIR = os.path.join(DATA_DIR, 'zencho')
GEO_IN = os.path.join(DATA_DIR, '..', 'public', 'data', 'tokyo23_crime.geojson')
OUTPUT = os.path.join(DATA_DIR, '..', 'public', 'data', 'tokyo23_zencho.geojson')

WARDS_23 = [
    '千代田区','中央区','港区','新宿区','文京区','台東区','墨田区','江東区',
    '品川区','目黒区','大田区','世田谷区','渋谷区','中野区','杉並区','豊島区',
    '北区','荒川区','板橋区','練馬区','足立区','葛飾区','江戸川区'
]

# 事案種別→英語キー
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

def main():
    print("=== 前兆事案認知情報 月別集計 ===")

    # Load all CSVs
    all_records = []
    for fname in ['R6.csv', 'R7.csv', 'R8.1.csv', 'R8.2.csv']:
        filepath = os.path.join(ZENCHO_DIR, fname)
        if not os.path.exists(filepath):
            print(f"  SKIP: {fname}")
            continue
        count = 0
        with open(filepath, encoding='shift_jis') as f:
            reader = csv.reader(f)
            header = next(reader)
            for row in reader:
                if len(row) < 6:
                    continue
                # 事案名, 発生年月, 発生曜日, 発生時, 発生区市町村, 発生場所, ...
                incident_type = row[0]
                month_str = row[1]
                ward = row[4]
                place = row[5]

                # 23区のみ
                if ward not in WARDS_23:
                    continue

                month = parse_month(month_str)
                if not month:
                    continue

                cat = CATEGORY_MAP.get(incident_type, 'other')
                full_name = ward + place
                norm_name = normalize(full_name)

                all_records.append({
                    'month': month,
                    'ward': ward,
                    'place': place,
                    'full_name': full_name,
                    'norm_name': norm_name,
                    'category': cat,
                })
                count += 1
        print(f"  {fname}: {count} records (23区)")

    print(f"\n総レコード数: {len(all_records)}")

    # Get all months sorted, filter to meaningful range
    all_months_raw = sorted(set(r['month'] for r in all_records))
    # Filter: keep 2024-01 onwards (main data period)
    all_months = [m for m in all_months_raw if m >= '2024-01']
    print(f"期間: {all_months[0]} 〜 {all_months[-1]} ({len(all_months)}ヶ月)")

    # Filter records to this period
    records = [r for r in all_records if r['month'] >= '2024-01']
    print(f"対象レコード: {len(records)}")

    # Category stats
    from collections import Counter
    cat_counts = Counter(r['category'] for r in records)
    print("\n事案種別:")
    for cat, count in cat_counts.most_common():
        print(f"  {CATEGORY_LABELS.get(cat, cat)}: {count}")

    # Aggregate: town_data[norm_name][month][category] = count
    town_data = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for r in records:
        town_data[r['norm_name']][r['month']][r['category']] += 1
        town_data[r['norm_name']][r['month']]['total'] += 1

    print(f"\n町丁目数: {len(town_data)}")

    # Load base GeoJSON
    print(f"\nGeoJSON読み込み: {GEO_IN}")
    with open(GEO_IN) as f:
        geo = json.load(f)

    # Build output
    out_features = []
    matched = 0
    geo_name_map = {}
    for feat in geo['features']:
        fn = feat['properties']['full_name']
        geo_name_map[normalize(fn)] = fn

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

    print(f"マッチした町丁目: {matched} / {len(town_data)}")

    # Show unmatched samples
    unmatched = [name for name in town_data if name not in geo_name_map]
    if unmatched:
        print(f"\n未マッチ (先頭10):")
        for name in sorted(unmatched)[:10]:
            print(f"  {name}")

    out_geo = {
        'type': 'FeatureCollection',
        'metadata': {
            'months': all_months,
            'categories': CATEGORY_LABELS,
            'source': '警視庁 前兆事案認知情報（CC BY 4.0準拠）',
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
    monthly_totals = defaultdict(int)
    for r in records:
        monthly_totals[r['month']] += 1
    print(f"\n月別件数:")
    for m in all_months:
        print(f"  {m}: {monthly_totals[m]}件")

if __name__ == '__main__':
    main()
