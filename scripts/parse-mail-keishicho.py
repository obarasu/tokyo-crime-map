#!/usr/bin/env python3
"""
メールけいしちょうCSVから犯罪関連データを抽出し、
町丁目名にマッチさせてGeoJSONに統合する
"""
import csv
import json
import os
import re
from collections import Counter, defaultdict

DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'data')
MAIL_CSV = os.path.join(DATA_DIR, 'mail_keishicho', 'all_data.csv')
GEOJSON_IN = os.path.join(DATA_DIR, '..', 'public', 'data', 'tokyo23_crime.geojson')
GEOJSON_OUT = os.path.join(DATA_DIR, '..', 'public', 'data', 'tokyo23_crime.geojson')

# 23区リスト
WARDS_23 = [
    '千代田区','中央区','港区','新宿区','文京区','台東区','墨田区','江東区',
    '品川区','目黒区','大田区','世田谷区','渋谷区','中野区','杉並区','豊島区',
    '北区','荒川区','板橋区','練馬区','足立区','葛飾区','江戸川区'
]

# 犯罪カテゴリマッピング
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

CATEGORY_LABELS = {
    'koekake': '声かけ・つきまとい',
    'waisetsu': '公然わいせつ',
    'goto': '強盗',
    'hittakuri': 'ひったくり',
    'boukou': '暴行',
    'tosatsu': '盗撮',
    'fushinsha': '不審者',
    'chikan': '痴漢',
    'torima': '通り魔',
    'hikinige': 'ひき逃げ',
    'settou': '窃盗',
    'shinnyuu': '侵入',
}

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

def extract_address(body):
    """本文から住所（区+町丁目）を抽出"""
    # パターン: XX区YY丁目
    m = re.search(r'((?:' + '|'.join(WARDS_23) + r')[^\s、。,（(]+?丁目)', body)
    if m:
        return m.group(1)
    # パターン: 東京都XX区YY丁目
    m = re.search(r'東京都((?:' + '|'.join(WARDS_23) + r')[^\s、。,（(]+?丁目)', body)
    if m:
        return m.group(1)
    return None

def extract_date(body, date_str):
    """日時文字列からYYYY-MMを抽出"""
    # 配信日時から年月を取得
    m = re.match(r'(\d{4})-(\d{2})', date_str)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return None

def classify_crime(title):
    """タイトルから犯罪カテゴリを判定"""
    for keyword, cat_id in CRIME_CATEGORIES.items():
        if keyword in title:
            return cat_id
    return None

def main():
    print("=== メールけいしちょう データ解析 ===")

    # CSV読み込み・パース
    incidents = []  # (year_month, ward_town, category)
    stats = Counter()
    addr_miss = 0

    with open(MAIL_CSV, encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        header = next(reader)
        for row in reader:
            if len(row) < 3:
                continue
            date_str, title, body = row[0], row[1], row[2]

            # 犯罪カテゴリ判定
            cat = classify_crime(title)
            if not cat:
                continue

            # 住所抽出
            addr = extract_address(body)
            if not addr:
                addr_miss += 1
                continue

            # 23区内のみ
            ward = None
            for w in WARDS_23:
                if addr.startswith(w):
                    ward = w
                    break
            if not ward:
                continue

            # 年月抽出
            ym = extract_date(body, date_str)
            if not ym:
                continue

            year = ym[:4]
            norm_addr = normalize(addr)

            incidents.append({
                'year': year,
                'year_month': ym,
                'address': norm_addr,
                'category': cat,
                'ward': ward,
            })
            stats[cat] += 1

    print(f"\n犯罪関連レコード: {len(incidents)} 件")
    print(f"住所抽出失敗: {addr_miss} 件")
    print("\nカテゴリ別:")
    for cat, count in stats.most_common():
        print(f"  {CATEGORY_LABELS.get(cat, cat)}: {count}")

    # 町丁目ごとに集計（年別 + カテゴリ別）
    # town_data[norm_name][year][category] = count
    town_data = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for inc in incidents:
        town_data[inc['address']][inc['year']][inc['category']] += 1
        town_data[inc['address']][inc['year']]['incident_total'] += 1

    print(f"\n町丁目数: {len(town_data)}")

    # GeoJSON読み込み
    print(f"\nGeoJSON読み込み: {GEOJSON_IN}")
    with open(GEOJSON_IN) as f:
        geo = json.load(f)

    # マッチング
    matched = 0
    for feat in geo['features']:
        full_name = feat['properties']['full_name']
        norm_name = normalize(full_name)

        if norm_name in town_data:
            matched += 1
            # incidents プロパティを追加
            feat['properties']['incidents'] = dict(town_data[norm_name])
            # 各年のデータをdict化
            for year in feat['properties']['incidents']:
                feat['properties']['incidents'][year] = dict(feat['properties']['incidents'][year])
        else:
            feat['properties']['incidents'] = {}

    print(f"マッチした町丁目: {matched} / {len(town_data)}")

    # マッチしなかった町丁目をサンプル表示
    geo_names = set()
    for feat in geo['features']:
        geo_names.add(normalize(feat['properties']['full_name']))

    unmatched = [name for name in town_data if name not in geo_names]
    if unmatched:
        print(f"\n未マッチ町丁目 (先頭10件):")
        for name in sorted(unmatched)[:10]:
            print(f"  {name}")

    # 出力
    with open(GEOJSON_OUT, 'w', encoding='utf-8') as f:
        json.dump(geo, f, ensure_ascii=False, separators=(',', ':'))

    size = os.path.getsize(GEOJSON_OUT)
    print(f"\n出力: {GEOJSON_OUT}")
    print(f"サイズ: {size / 1024 / 1024:.1f} MB")

if __name__ == '__main__':
    main()
