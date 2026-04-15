#!/usr/bin/env python3
"""
犯罪データCSV + 町丁目GeoJSONを結合して、MapLibre用のGeoJSONを生成する
"""
import csv
import json
import os
import sys

DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'data')
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), '..', 'public', 'data')

# 年度→西暦マッピング
YEAR_MAP = {
    'H31': 2019, 'R2': 2020, 'R3': 2021, 'R4': 2022,
    'R5': 2023, 'R6': 2024, 'R7': 2025, 'R8': 2026
}

WARDS_23 = [
    '千代田区','中央区','港区','新宿区','文京区','台東区','墨田区','江東区',
    '品川区','目黒区','大田区','世田谷区','渋谷区','中野区','杉並区','豊島区',
    '北区','荒川区','板橋区','練馬区','足立区','葛飾区','江戸川区'
]

def normalize(name):
    """町丁目名を正規化"""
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

def load_csv(filepath, year):
    """警視庁CSVを読み込み、町丁目→犯罪データの辞書を返す"""
    data = {}
    with open(filepath, encoding='shift_jis') as f:
        reader = csv.reader(f)
        header = next(reader)
        for row in reader:
            name = row[0]
            if not any(name.startswith(w) for w in WARDS_23):
                continue
            norm = normalize(name)
            if norm.endswith('計') or '不詳' in norm or norm in WARDS_23:
                continue
            try:
                total = int(row[1]) if row[1] else 0
                violent = int(row[5]) if row[5] else 0  # 粗暴犯計
                theft_break = int(row[11]) if row[11] else 0  # 侵入窃盗計
                theft_nonbreak = int(row[20]) if len(row) > 20 and row[20] else 0  # 非侵入窃盗計
                other = int(row[30]) if len(row) > 30 and row[30] else 0  # その他計
                felony = int(row[2]) if row[2] else 0  # 凶悪犯計
            except (ValueError, IndexError):
                total = violent = theft_break = theft_nonbreak = other = felony = 0

            data[norm] = {
                'total': total,
                'felony': felony,
                'violent': violent,
                'theft_break': theft_break,
                'theft_nonbreak': theft_nonbreak,
                'other': other
            }
    return data

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # GeoJSON読み込み
    geojson_path = os.path.join(DATA_DIR, 'tokyo23_chocho.geojson')
    with open(geojson_path) as f:
        geo = json.load(f)

    print(f"GeoJSON features: {len(geo['features'])}")

    # 各年度のCSVを読み込み
    all_years = {}
    csv_dir = os.path.join(DATA_DIR, 'csv')
    for code, year in sorted(YEAR_MAP.items(), key=lambda x: x[1]):
        filepath = os.path.join(csv_dir, f'{code}.csv')
        if os.path.exists(filepath):
            data = load_csv(filepath, year)
            all_years[year] = data
            print(f"  {code} ({year}): {len(data)} entries")

    # GeoJSONに犯罪データを埋め込む
    matched = 0
    unmatched = 0
    for feat in geo['features']:
        full_name = feat['properties']['full_name']
        norm_name = normalize(full_name)

        # 各年度のデータを埋め込む
        yearly = {}
        for year, data in all_years.items():
            if norm_name in data:
                yearly[str(year)] = data[norm_name]
                matched += 1
            else:
                yearly[str(year)] = {'total': 0, 'felony': 0, 'violent': 0, 'theft_break': 0, 'theft_nonbreak': 0, 'other': 0}
                unmatched += 1

        feat['properties']['crime'] = yearly
        # 最新年の総合計をデフォルト表示用に
        latest_year = str(max(YEAR_MAP.values()))
        feat['properties']['total'] = yearly.get(latest_year, {}).get('total', 0)

    print(f"\nMatched: {matched}, Unmatched: {unmatched}")
    print(f"Match rate: {matched/(matched+unmatched)*100:.1f}%")

    # 出力（ファイルサイズ削減のため座標精度を6桁に）
    output_path = os.path.join(OUTPUT_DIR, 'tokyo23_crime.geojson')

    # 座標精度を下げてファイルサイズ削減
    for feat in geo['features']:
        geom = feat['geometry']
        if geom['type'] == 'Polygon':
            geom['coordinates'] = [
                [[round(c[0], 5), round(c[1], 5)] for c in ring]
                for ring in geom['coordinates']
            ]
        elif geom['type'] == 'MultiPolygon':
            geom['coordinates'] = [
                [
                    [[round(c[0], 5), round(c[1], 5)] for c in ring]
                    for ring in poly
                ]
                for poly in geom['coordinates']
            ]

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(geo, f, ensure_ascii=False, separators=(',', ':'))

    size = os.path.getsize(output_path)
    print(f"\nOutput: {output_path}")
    print(f"Size: {size / 1024 / 1024:.1f} MB")

if __name__ == '__main__':
    main()
