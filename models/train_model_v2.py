#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Airbnb巴塞罗那房源定价预测 — 完整分析流程
============================================
1. 数据读取与清洗
2. 探索性数据分析（EDA）
3. 特征工程
4. 机器学习回归建模
5. 模型评估与对比

使用说明：
- 将此脚本与数据文件放在同一目录下
- 或修改 DATA_DIR 变量指向数据文件所在目录
- 数据文件命名：listings.csv, calendar.csv, reviews.csv
"""

import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.colors import LinearSegmentedColormap
import seaborn as sns
from sklearn.model_selection import train_test_split, cross_val_score, GridSearchCV
from sklearn.preprocessing import StandardScaler, LabelEncoder, OneHotEncoder
from sklearn.linear_model import LinearRegression, Ridge, Lasso
from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor
from sklearn.metrics import mean_squared_error, mean_absolute_error, r2_score
from sklearn.feature_selection import SelectKBest, f_regression, VarianceThreshold
import xgboost as xgb
import lightgbm as lgb
import warnings
import json
import os
import re
import glob
from collections import Counter

warnings.filterwarnings('ignore')

# ===================== 中文字体配置 =====================
plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans', 'Arial Unicode MS']
plt.rcParams['axes.unicode_minus'] = False

def setup_chinese_font():
    """配置matplotlib中文字体（跨平台）"""
    # Windows字体路径
    win_fonts = [
        'C:/Windows/Fonts/simhei.ttf',
        'C:/Windows/Fonts/msyh.ttc',
        'C:/Windows/Fonts/simsun.ttc',
    ]
    # Linux字体路径
    linux_fonts = [
        '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
        '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc',
    ]
    # macOS字体路径
    mac_fonts = [
        '/System/Library/Fonts/PingFang.ttc',
        '/Library/Fonts/Arial Unicode.ttf',
    ]
    
    all_fonts = win_fonts + linux_fonts + mac_fonts
    for fp in all_fonts:
        if os.path.exists(fp):
            try:
                fm.fontManager.addfont(fp)
                prop = fm.FontProperties(fname=fp)
                plt.rcParams['font.sans-serif'] = [prop.get_name()] + plt.rcParams['font.sans-serif']
                print(f"已加载中文字体: {prop.get_name()}")
                return prop.get_name()
            except:
                continue
    
    print("提示: 未找到中文字体，图表标签将使用英文")
    return None

CHINESE_FONT = setup_chinese_font()

# ===================== 路径配置（自动检测） =====================
def find_data_files():
    """自动查找数据文件"""
    # 获取脚本所在目录
    script_dir = os.path.dirname(os.path.abspath(__file__))
    
    # 可能的数据目录
    possible_dirs = [
        script_dir,  # 脚本所在目录
        os.path.join(script_dir, 'data'),  # data子目录
        os.path.join(script_dir, '.uploads'),  # .uploads子目录
        os.path.dirname(script_dir),  # 上级目录
    ]
    
    # 查找数据文件
    for data_dir in possible_dirs:
        if not os.path.exists(data_dir):
            continue
            
        # 查找listings.csv
        listings_files = glob.glob(os.path.join(data_dir, '*listings*.csv'))
        listings_files = [f for f in listings_files if 'calendar' not in f.lower()]
        
        # 查找calendar.csv
        calendar_files = glob.glob(os.path.join(data_dir, '*calendar*.csv'))
        
        # 查找reviews.csv
        reviews_files = glob.glob(os.path.join(data_dir, '*reviews*.csv'))
        reviews_files = [f for f in reviews_files if 'calendar' not in f.lower()]
        
        if listings_files and calendar_files and reviews_files:
            print(f"数据目录: {data_dir}")
            return data_dir, listings_files[0], calendar_files[0], reviews_files[0]
    
    return None, None, None, None

# 自动检测数据文件
DATA_DIR, LISTINGS_FILE, CALENDAR_FILE, REVIEWS_FILE = find_data_files()

if DATA_DIR is None:
    print("=" * 60)
    print("错误: 未找到数据文件！")
    print("=" * 60)
    print("\n请确保以下文件存在:")
    print("  - listings.csv (或包含listings的csv文件)")
    print("  - calendar.csv (或包含calendar的csv文件)")
    print("  - reviews.csv (或包含reviews的csv文件)")
    print("\n文件应放在以下位置之一:")
    print("  1. 脚本所在目录")
    print("  2. 脚本所在目录的data子目录")
    print("\n或者手动修改代码中的路径配置:")
    print("  DATA_DIR = '你的数据目录路径'")
    print("  LISTINGS_FILE = 'listings.csv完整路径'")
    print("  CALENDAR_FILE = 'calendar.csv完整路径'")
    print("  REVIEWS_FILE = 'reviews.csv完整路径'")
    exit(1)

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))
FIG_DIR = os.path.join(OUTPUT_DIR, 'figures')
os.makedirs(FIG_DIR, exist_ok=True)

print(f"listings: {LISTINGS_FILE}")
print(f"calendar: {CALENDAR_FILE}")
print(f"reviews: {REVIEWS_FILE}")
print(f"输出目录: {OUTPUT_DIR}")
print()

# ===================== 全局结果存储 =====================
results = {}

def save_fig(fig, name, dpi=150):
    """保存图表"""
    path = os.path.join(FIG_DIR, f'{name}.png')
    fig.savefig(path, dpi=dpi, bbox_inches='tight', facecolor='white')
    plt.close(fig)
    print(f"  已保存: {path}")
    return path


# ============================================================
# 第一部分：数据读取与清洗
# ============================================================
def load_and_clean_data():
    """读取并清洗三个数据集"""
    print("=" * 60)
    print("第一部分：数据读取与清洗")
    print("=" * 60)

    # --- 1.1 读取数据 ---
    print("\n[1.1] 读取数据...")
    listings = pd.read_csv(LISTINGS_FILE, low_memory=False)
    calendar = pd.read_csv(CALENDAR_FILE)
    reviews = pd.read_csv(REVIEWS_FILE)

    print(f"  listings: {listings.shape[0]} 行 × {listings.shape[1]} 列")
    print(f"  calendar: {calendar.shape[0]} 行 × {calendar.shape[1]} 列")
    print(f"  reviews:  {reviews.shape[0]} 行 × {reviews.shape[1]} 列")

    results['raw_data'] = {
        'listings_rows': listings.shape[0],
        'listings_cols': listings.shape[1],
        'calendar_rows': calendar.shape[0],
        'reviews_rows': reviews.shape[0],
    }

    # --- 1.2 清洗listings ---
    print("\n[1.2] 清洗listings数据...")

    # 价格处理：去除$符号，转为float
    def parse_price(x):
        if pd.isna(x):
            return np.nan
        if isinstance(x, str):
            x = x.replace('$', '').replace(',', '').strip()
            try:
                return float(x)
            except:
                return np.nan
        return float(x)

    listings['price'] = listings['price'].apply(parse_price)
    if 'cleaning_fee' in listings.columns:
        listings['cleaning_fee'] = listings['cleaning_fee'].apply(parse_price)
    if 'extra_people' in listings.columns:
        listings['extra_people'] = listings['extra_people'].apply(parse_price)
    if 'security_deposit' in listings.columns:
        listings['security_deposit'] = listings['security_deposit'].apply(parse_price)

    # 过滤掉价格为空或异常的记录
    before = len(listings)
    listings = listings[listings['price'].notna() & (listings['price'] > 0)]
    listings = listings[listings['price'] <= listings['price'].quantile(0.99)]  # 去除极端高价
    after = len(listings)
    print(f"  价格过滤: {before} -> {after} (去除 {before - after} 条)")

    # 布尔值转换
    bool_cols = ['host_is_superhost', 'host_has_profile_pic', 'host_identity_verified',
                 'instant_bookable', 'is_location_exact', 'requires_license']
    for col in bool_cols:
        if col in listings.columns:
            listings[col] = listings[col].map({'t': 1, 'f': 0}).fillna(0).astype(int)

    # 填充数值型缺失值
    num_cols = ['bathrooms', 'bedrooms', 'beds', 'review_scores_rating',
                'review_scores_accuracy', 'review_scores_cleanliness',
                'review_scores_checkin', 'review_scores_communication',
                'review_scores_location', 'review_scores_value',
                'reviews_per_month', 'host_listings_count']
    for col in num_cols:
        if col in listings.columns:
            median_val = listings[col].median()
            listings[col] = listings[col].fillna(median_val)

    # 填充分类变量缺失值
    cat_cols = ['property_type', 'room_type', 'bed_type', 'cancellation_policy',
                'neighbourhood_cleansed', 'neighbourhood_group_cleansed',
                'host_response_time']
    for col in cat_cols:
        if col in listings.columns:
            listings[col] = listings[col].fillna('Unknown')

    # 清洗费用字段缺失值
    if 'cleaning_fee' in listings.columns:
        listings['cleaning_fee'] = listings['cleaning_fee'].fillna(0)
    if 'security_deposit' in listings.columns:
        listings['security_deposit'] = listings['security_deposit'].fillna(0)

    print(f"  清洗后listings: {listings.shape[0]} 行")

    # --- 1.3 清洗calendar ---
    print("\n[1.3] 清洗calendar数据...")
    calendar['available'] = calendar['available'].map({'t': 1, 'f': 0})
    if 'price' in calendar.columns:
        calendar['price'] = calendar['price'].apply(parse_price)
    calendar['date'] = pd.to_datetime(calendar['date'])

    # 计算每个房源的日历特征
    calendar_agg = {'listing_id': 'first'}
    if 'price' in calendar.columns:
        calendar_agg.update({
            'avg_calendar_price': ('price', 'mean'),
            'min_calendar_price': ('price', 'min'),
            'max_calendar_price': ('price', 'max'),
            'std_calendar_price': ('price', 'std'),
        })
    calendar_agg.update({
        'availability_days': ('available', 'sum'),
        'total_days': ('available', 'count'),
    })
    
    calendar_features = calendar.groupby('listing_id').agg(**{
        k: v for k, v in calendar_agg.items() if k != 'listing_id'
    }).reset_index()
    
    calendar_features['availability_rate'] = calendar_features['availability_days'] / calendar_features['total_days']
    calendar_features['occupancy_rate'] = 1 - calendar_features['availability_rate']
    calendar_features = calendar_features.drop(columns=['total_days'], errors='ignore')

    print(f"  calendar特征提取: {calendar_features.shape[0]} 个房源")

    # --- 1.4 清洗reviews ---
    print("\n[1.4] 清洗reviews数据...")
    reviews['date'] = pd.to_datetime(reviews['date'])

    # 计算评论特征
    review_features = reviews.groupby('listing_id').agg(
        total_reviews=('id', 'count'),
        first_review_date=('date', 'min'),
        last_review_date=('date', 'max'),
    ).reset_index()

    review_features['review_span_days'] = (review_features['last_review_date'] - review_features['first_review_date']).dt.days
    review_features['reviews_per_day'] = review_features['total_reviews'] / (review_features['review_span_days'] + 1)
    review_features = review_features.drop(columns=['first_review_date', 'last_review_date'])

    print(f"  reviews特征提取: {review_features.shape[0]} 个房源")

    # --- 1.5 合并数据 ---
    print("\n[1.5] 合并数据集...")
    
    # 获取listing_id列名
    id_col = 'id' if 'id' in listings.columns else 'listing_id'
    
    df = listings.merge(calendar_features, left_on=id_col, right_on='listing_id', how='left')
    df = df.merge(review_features, left_on=id_col, right_on='listing_id', how='left', suffixes=('', '_review'))
    df = df.drop(columns=['listing_id', 'listing_id_review'], errors='ignore')

    print(f"  合并后数据集: {df.shape[0]} 行 × {df.shape[1]} 列")

    results['cleaned_data'] = {
        'rows': df.shape[0],
        'cols': df.shape[1],
        'price_range': [float(df['price'].min()), float(df['price'].max())],
        'price_mean': float(df['price'].mean()),
        'price_median': float(df['price'].median()),
        'price_std': float(df['price'].std()),
    }

    print(f"\n  价格统计: 均值=${results['cleaned_data']['price_mean']:.2f}, "
          f"中位数=${results['cleaned_data']['price_median']:.2f}, "
          f"范围=[${results['cleaned_data']['price_range'][0]:.0f}, ${results['cleaned_data']['price_range'][1]:.0f}]")

    return df


# ============================================================
# 第二部分：探索性数据分析（EDA）
# ============================================================
def eda(df):
    """探索性数据分析"""
    print("\n" + "=" * 60)
    print("第二部分：探索性数据分析（EDA）")
    print("=" * 60)

    # --- 2.1 房价分布 ---
    print("\n[2.1] 房价分布分析...")
    fig, axes = plt.subplots(1, 3, figsize=(18, 5))

    # 原始价格分布
    axes[0].hist(df['price'], bins=80, color='#FF5A5F', alpha=0.8, edgecolor='white')
    axes[0].set_title('Price Distribution (Raw)', fontsize=14, fontweight='bold')
    axes[0].set_xlabel('Price ($)', fontsize=12)
    axes[0].set_ylabel('Frequency', fontsize=12)

    # 对数价格分布
    axes[1].hist(np.log1p(df['price']), bins=80, color='#00A699', alpha=0.8, edgecolor='white')
    axes[1].set_title('Log(Price+1) Distribution', fontsize=14, fontweight='bold')
    axes[1].set_xlabel('Log(Price+1)', fontsize=12)
    axes[1].set_ylabel('Frequency', fontsize=12)

    # 箱线图
    bp = axes[2].boxplot(df['price'], vert=True, patch_artist=True,
                         boxprops=dict(facecolor='#FF5A5F', alpha=0.6),
                         medianprops=dict(color='black', linewidth=2))
    axes[2].set_title('Price Boxplot', fontsize=14, fontweight='bold')
    axes[2].set_ylabel('Price ($)', fontsize=12)

    plt.tight_layout()
    save_fig(fig, '01_price_distribution')

    # --- 2.2 房型分析 ---
    print("\n[2.2] 房型分析...")
    if 'room_type' in df.columns:
        fig, axes = plt.subplots(1, 2, figsize=(16, 6))

        room_counts = df['room_type'].value_counts()
        colors = ['#FF5A5F', '#00A699', '#FC642D', '#7B0051']
        axes[0].bar(room_counts.index, room_counts.values, color=colors[:len(room_counts)])
        axes[0].set_title('Room Type Count', fontsize=14, fontweight='bold')
        axes[0].set_ylabel('Count', fontsize=12)
        for i, v in enumerate(room_counts.values):
            axes[0].text(i, v + 100, str(v), ha='center', fontsize=11, fontweight='bold')

        room_price = df.groupby('room_type')['price'].agg(['mean', 'median']).sort_values('mean', ascending=False)
        x = np.arange(len(room_price))
        w = 0.35
        axes[1].bar(x - w/2, room_price['mean'], w, label='Mean', color='#FF5A5F', alpha=0.8)
        axes[1].bar(x + w/2, room_price['median'], w, label='Median', color='#00A699', alpha=0.8)
        axes[1].set_xticks(x)
        axes[1].set_xticklabels(room_price.index, rotation=15)
        axes[1].set_title('Price by Room Type', fontsize=14, fontweight='bold')
        axes[1].set_ylabel('Price ($)', fontsize=12)
        axes[1].legend()

        plt.tight_layout()
        save_fig(fig, '02_room_type_analysis')

        results['room_type_stats'] = room_price.to_dict()

    # --- 2.3 区域分析 ---
    print("\n[2.3] 区域分析...")
    district_col = 'neighbourhood_group_cleansed' if 'neighbourhood_group_cleansed' in df.columns else 'neighbourhood_cleansed'
    if district_col in df.columns:
        fig, axes = plt.subplots(1, 2, figsize=(16, 6))

        district_counts = df[district_col].value_counts()
        axes[0].barh(district_counts.index, district_counts.values, color='#00A699', alpha=0.8)
        axes[0].set_title('Listing Count by District', fontsize=14, fontweight='bold')
        axes[0].set_xlabel('Count', fontsize=12)

        district_price = df.groupby(district_col)['price'].mean().sort_values(ascending=False)
        axes[1].barh(district_price.index, district_price.values, color='#FF5A5F', alpha=0.8)
        axes[1].set_title('Average Price by District', fontsize=14, fontweight='bold')
        axes[1].set_xlabel('Price ($)', fontsize=12)

        plt.tight_layout()
        save_fig(fig, '03_district_analysis')

        results['district_stats'] = district_price.to_dict()

    # --- 2.4 地理分布散点图 ---
    print("\n[2.4] 地理分布散点图...")
    if 'longitude' in df.columns and 'latitude' in df.columns:
        fig, ax = plt.subplots(figsize=(12, 10))
        sample = df.sample(min(5000, len(df)), random_state=42)
        scatter = ax.scatter(sample['longitude'], sample['latitude'],
                             c=sample['price'], cmap='YlOrRd', alpha=0.5,
                             s=8, vmin=0, vmax=sample['price'].quantile(0.95))
        plt.colorbar(scatter, ax=ax, label='Price ($)', shrink=0.8)
        ax.set_title('Airbnb Listings Geographic Distribution', fontsize=16, fontweight='bold')
        ax.set_xlabel('Longitude', fontsize=12)
        ax.set_ylabel('Latitude', fontsize=12)
        ax.set_aspect('equal')
        save_fig(fig, '04_geographic_distribution')

    # --- 2.5 数值特征相关性 ---
    print("\n[2.5] 数值特征相关性分析...")
    num_features = ['price', 'accommodates', 'bathrooms', 'bedrooms', 'beds',
                    'number_of_reviews', 'review_scores_rating', 'availability_365',
                    'cleaning_fee', 'minimum_nights', 'latitude', 'longitude']
    num_features = [f for f in num_features if f in df.columns]
    if len(num_features) > 2:
        corr = df[num_features].corr()

        fig, ax = plt.subplots(figsize=(12, 10))
        mask = np.triu(np.ones_like(corr, dtype=bool))
        sns.heatmap(corr, mask=mask, annot=True, fmt='.2f', cmap='RdBu_r',
                    center=0, ax=ax, square=True, linewidths=0.5,
                    annot_kws={'size': 8})
        ax.set_title('Feature Correlation Heatmap', fontsize=16, fontweight='bold')
        plt.tight_layout()
        save_fig(fig, '05_correlation_heatmap')

    # --- 2.6 关键特征与价格的关系 ---
    print("\n[2.6] 关键特征与价格的关系...")
    fig, axes = plt.subplots(2, 3, figsize=(18, 12))

    # accommodates
    if 'accommodates' in df.columns:
        acc_price = df.groupby('accommodates')['price'].median()
        axes[0, 0].bar(acc_price.index, acc_price.values, color='#FF5A5F', alpha=0.8)
        axes[0, 0].set_title('Median Price by Accommodates', fontsize=12, fontweight='bold')
        axes[0, 0].set_xlabel('Accommodates')
        axes[0, 0].set_ylabel('Median Price ($)')

    # bedrooms
    if 'bedrooms' in df.columns:
        bed_price = df.groupby('bedrooms')['price'].median().dropna()
        axes[0, 1].bar(bed_price.index.astype(int), bed_price.values, color='#00A699', alpha=0.8)
        axes[0, 1].set_title('Median Price by Bedrooms', fontsize=12, fontweight='bold')
        axes[0, 1].set_xlabel('Bedrooms')
        axes[0, 1].set_ylabel('Median Price ($)')

    # review_scores_rating
    if 'review_scores_rating' in df.columns:
        axes[0, 2].scatter(df['review_scores_rating'], df['price'], alpha=0.1, s=5, color='#FC642D')
        axes[0, 2].set_title('Price vs Review Score', fontsize=12, fontweight='bold')
        axes[0, 2].set_xlabel('Review Score Rating')
        axes[0, 2].set_ylabel('Price ($)')

    # number_of_reviews
    if 'number_of_reviews' in df.columns:
        axes[1, 0].scatter(df['number_of_reviews'], df['price'], alpha=0.1, s=5, color='#7B0051')
        axes[1, 0].set_title('Price vs Number of Reviews', fontsize=12, fontweight='bold')
        axes[1, 0].set_xlabel('Number of Reviews')
        axes[1, 0].set_ylabel('Price ($)')

    # availability_365
    if 'availability_365' in df.columns:
        axes[1, 1].scatter(df['availability_365'], df['price'], alpha=0.1, s=5, color='#004B87')
        axes[1, 1].set_title('Price vs Availability (365 days)', fontsize=12, fontweight='bold')
        axes[1, 1].set_xlabel('Availability (days)')
        axes[1, 1].set_ylabel('Price ($)')

    # minimum_nights
    if 'minimum_nights' in df.columns:
        df_viz = df[df['minimum_nights'] <= 30]
        mn_price = df_viz.groupby('minimum_nights')['price'].median()
        axes[1, 2].bar(mn_price.index, mn_price.values, color='#FF5A5F', alpha=0.8)
        axes[1, 2].set_title('Median Price by Min Nights (<=30)', fontsize=12, fontweight='bold')
        axes[1, 2].set_xlabel('Minimum Nights')
        axes[1, 2].set_ylabel('Median Price ($)')

    plt.tight_layout()
    save_fig(fig, '06_feature_relationships')

    # --- 2.7 设施分析 ---
    print("\n[2.7] 设施(Amenities)分析...")
    if 'amenities' in df.columns:
        all_amenities = []
        for am in df['amenities'].dropna():
            try:
                items = am.strip('{}').replace('"', '').split(',')
                all_amenities.extend([i.strip() for i in items if i.strip()])
            except:
                pass

        amenity_counts = Counter(all_amenities)
        top_amenities = amenity_counts.most_common(20)

        fig, ax = plt.subplots(figsize=(12, 8))
        names = [a[0] for a in top_amenities][::-1]
        counts = [a[1] for a in top_amenities][::-1]
        ax.barh(names, counts, color='#00A699', alpha=0.8)
        ax.set_title('Top 20 Amenities', fontsize=16, fontweight='bold')
        ax.set_xlabel('Count', fontsize=12)
        plt.tight_layout()
        save_fig(fig, '07_top_amenities')

        results['top_amenities'] = top_amenities[:10]

    # --- 2.8 超级房东分析 ---
    print("\n[2.8] 超级房东分析...")
    if 'host_is_superhost' in df.columns:
        fig, axes = plt.subplots(1, 2, figsize=(14, 6))

        superhost_price = df.groupby('host_is_superhost')['price'].agg(['mean', 'median', 'count'])
        bars = axes[0].bar(['Non-Superhost', 'Superhost'], superhost_price['mean'],
                           color=['#999999', '#FF5A5F'], alpha=0.8)
        axes[0].set_title('Average Price: Superhost vs Non-Superhost', fontsize=14, fontweight='bold')
        axes[0].set_ylabel('Average Price ($)', fontsize=12)
        for i, (bar, val) in enumerate(zip(bars, superhost_price['mean'])):
            cnt = int(superhost_price.iloc[i]['count'])
            axes[0].text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1,
                         f'${val:.1f}\n(n={cnt})',
                         ha='center', fontsize=11)

        # Superhost比例
        sh_counts = df['host_is_superhost'].value_counts()
        axes[1].pie(sh_counts.values, labels=['Non-Superhost', 'Superhost'],
                    autopct='%1.1f%%', colors=['#999999', '#FF5A5F'],
                    startangle=90, textprops={'fontsize': 12})
        axes[1].set_title('Superhost Distribution', fontsize=14, fontweight='bold')

        plt.tight_layout()
        save_fig(fig, '08_superhost_analysis')

    print("\nEDA完成！共生成8张分析图表。")
    return df


# ============================================================
# 第三部分：特征工程
# ============================================================
def feature_engineering(df):
    """特征工程：提取、转换、筛选特征"""
    print("\n" + "=" * 60)
    print("第三部分：特征工程")
    print("=" * 60)

    df = df.copy()

    # --- 3.1 设施特征提取 ---
    print("\n[3.1] 设施特征提取...")
    key_amenities = [
        'WiFi', 'Air conditioning', 'Kitchen', 'Washer', 'Heating',
        'TV', 'Elevator', 'Parking', 'Pool', 'Gym',
        'Essentials', 'Shampoo', 'Hair dryer', 'Iron', 'Hot tub',
        'Dryer', 'Dishwasher', 'Breakfast', 'Indoor fireplace', 'Cable TV',
        'Smoke detector', 'Carbon monoxide detector', 'Fire extinguisher',
        'Lock on bedroom door', 'Hangers', 'Laptop-friendly workspace',
        'Self check-in', 'Check-in lockbox', '24-hour check-in', 'Smart lock'
    ]

    if 'amenities' in df.columns:
        for amenity in key_amenities:
            col_name = f'amenity_{amenity.lower().replace(" ", "_").replace("-", "_")}'
            df[col_name] = df['amenities'].apply(
                lambda x: 1 if isinstance(x, str) and amenity.lower() in x.lower() else 0
            )

        df['amenity_count'] = df['amenities'].apply(
            lambda x: len(x.strip('{}').split(',')) if isinstance(x, str) else 0
        )

    amenity_cols = [c for c in df.columns if c.startswith('amenity_')]
    print(f"  提取了 {len(amenity_cols)} 个设施特征")

    # --- 3.2 文本特征 ---
    print("\n[3.2] 文本特征提取...")
    text_cols = ['name', 'summary', 'description', 'space', 'neighborhood_overview']
    for col in text_cols:
        if col in df.columns:
            df[f'{col}_length'] = df[col].apply(lambda x: len(str(x)) if pd.notna(x) else 0)

    text_feat_cols = [c for c in df.columns if c.endswith('_length')]
    print(f"  提取了 {len(text_feat_cols)} 个文本长度特征")

    # --- 3.3 房东特征 ---
    print("\n[3.3] 房东特征处理...")
    if 'host_since' in df.columns:
        df['host_since'] = pd.to_datetime(df['host_since'], errors='coerce')
        reference_date = pd.Timestamp('2017-04-08')
        df['host_days'] = (reference_date - df['host_since']).dt.days
        df['host_days'] = df['host_days'].fillna(0)

    # host_response_time编码
    if 'host_response_time' in df.columns:
        response_map = {
            'within an hour': 4, 'within a few hours': 3,
            'within a day': 2, 'a few days or more': 1, 'Unknown': 0
        }
        df['host_response_score'] = df['host_response_time'].map(response_map).fillna(0)

    # --- 3.4 位置特征 ---
    print("\n[3.4] 位置特征...")
    if 'latitude' in df.columns and 'longitude' in df.columns:
        # 到市中心的距离（巴塞罗那市中心大约在 Plaça Catalunya: 41.3874, 2.1686）
        center_lat, center_lon = 41.3874, 2.1686
        df['distance_to_center'] = np.sqrt(
            (df['latitude'] - center_lat)**2 + (df['longitude'] - center_lon)**2
        )

    # --- 3.5 价格相关特征 ---
    print("\n[3.5] 价格衍生特征...")
    df['price_per_accommodate'] = df['price'] / (df['accommodates'] + 1)
    if 'bedrooms' in df.columns:
        df['price_per_bedroom'] = df['price'] / (df['bedrooms'].fillna(1) + 1)
    if 'cleaning_fee' in df.columns:
        df['has_cleaning_fee'] = (df['cleaning_fee'] > 0).astype(int)
    if 'security_deposit' in df.columns:
        df['has_security_deposit'] = (df['security_deposit'] > 0).astype(int)
    if 'cleaning_fee' in df.columns:
        df['total_cost'] = df['price'] + df['cleaning_fee']

    # --- 3.6 分类变量编码 ---
    print("\n[3.6] 分类变量编码...")

    # 高基数分类变量：neighbourhood_cleansed
    if 'neighbourhood_cleansed' in df.columns:
        le_neigh = LabelEncoder()
        df['neighbourhood_encoded'] = le_neigh.fit_transform(df['neighbourhood_cleansed'].astype(str))

    # 低基数分类变量：One-Hot编码
    cat_features_ohe = ['room_type', 'cancellation_policy', 'property_type', 'bed_type',
                        'neighbourhood_group_cleansed']
    existing_cat = [c for c in cat_features_ohe if c in df.columns]

    # 对于property_type，只保留前10个类别，其余合并为Other
    if 'property_type' in df.columns:
        top_props = df['property_type'].value_counts().head(10).index
        df['property_type'] = df['property_type'].apply(lambda x: x if x in top_props else 'Other')

    df = pd.get_dummies(df, columns=existing_cat, drop_first=True, dtype=int)
    print(f"  One-Hot编码: {existing_cat}")

    # --- 3.7 选择建模特征 ---
    print("\n[3.7] 选择建模特征...")

    # 定义候选数值特征
    model_features = [
        # 房源属性
        'accommodates', 'bathrooms', 'bedrooms', 'beds',
        # 房东属性
        'host_is_superhost', 'host_has_profile_pic', 'host_identity_verified',
        'host_listings_count', 'host_days', 'host_response_score',
        # 位置
        'latitude', 'longitude', 'distance_to_center', 'neighbourhood_encoded',
        # 评论
        'number_of_reviews', 'review_scores_rating', 'review_scores_accuracy',
        'review_scores_cleanliness', 'review_scores_checkin',
        'review_scores_communication', 'review_scores_location', 'review_scores_value',
        'reviews_per_month',
        # 可用性
        'availability_30', 'availability_60', 'availability_90', 'availability_365',
        # 费用
        'cleaning_fee', 'security_deposit', 'extra_people', 'guests_included',
        'minimum_nights', 'maximum_nights',
        # 日历特征
        'avg_calendar_price', 'min_calendar_price', 'max_calendar_price',
        'std_calendar_price', 'availability_rate', 'occupancy_rate',
        # 评论特征
        'total_reviews', 'review_span_days', 'reviews_per_day',
        # 设施
        'amenity_count',
        # 文本长度
        'name_length', 'summary_length', 'description_length',
        # 衍生
        'has_cleaning_fee', 'has_security_deposit', 'instant_bookable',
    ]

    # 添加设施特征
    model_features.extend([c for c in df.columns if c.startswith('amenity_') and c != 'amenity_count'])

    # 添加One-Hot编码特征
    ohe_cols = [c for c in df.columns if any(c.startswith(f'{cat}_') for cat in existing_cat)]
    model_features.extend(ohe_cols)

    # 只保留存在的特征
    model_features = [f for f in model_features if f in df.columns]

    # 去除包含目标变量的特征
    model_features = [f for f in model_features if f not in ['price', 'price_per_accommodate', 'price_per_bedroom', 'total_cost']]

    print(f"  候选特征数: {len(model_features)}")

    # 检查缺失值
    X = df[model_features].copy()
    missing = X.isnull().sum()
    missing = missing[missing > 0]
    if len(missing) > 0:
        print(f"  填充缺失值: {len(missing)} 个特征有缺失")
        for col in missing.index:
            if X[col].dtype in ['float64', 'int64']:
                X[col] = X[col].fillna(X[col].median())
            else:
                X[col] = X[col].fillna(0)

    y = df['price']

    # --- 3.8 特征重要性初步筛选 ---
    print("\n[3.8] 特征相关性筛选...")
    # 去除方差为0的特征
    vt = VarianceThreshold(threshold=0.01)
    X_vt = vt.fit_transform(X)
    kept_features = [model_features[i] for i in range(len(model_features)) if vt.get_support()[i]]
    print(f"  方差筛选后: {len(kept_features)} 个特征")

    X = pd.DataFrame(X_vt, columns=kept_features, index=X.index)

    # 计算与目标变量的相关系数
    correlations = X.corrwith(y).abs().sort_values(ascending=False)
    print(f"  与价格相关性最高的前10个特征:")
    for feat, corr_val in correlations.head(10).items():
        print(f"    {feat}: {corr_val:.4f}")

    results['feature_engineering'] = {
        'total_features': len(kept_features),
        'top_correlated': [(f, float(c)) for f, c in correlations.head(15).items()],
    }

    return X, y, kept_features


# ============================================================
# 第四部分：机器学习建模
# ============================================================
def build_models(X, y, feature_names):
    """构建并训练多种回归模型"""
    print("\n" + "=" * 60)
    print("第四部分：机器学习建模与评估")
    print("=" * 60)

    # --- 4.1 数据分割 ---
    print("\n[4.1] 数据分割...")
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )
    print(f"  训练集: {X_train.shape[0]} 条")
    print(f"  测试集: {X_test.shape[0]} 条")

    # 标准化（用于线性模型）
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)

    # --- 4.2 定义模型 ---
    print("\n[4.2] 定义模型...")
    models = {
        'Linear Regression': LinearRegression(),
        'Ridge Regression': Ridge(alpha=10),
        'Lasso Regression': Lasso(alpha=1),
        'Random Forest': RandomForestRegressor(
            n_estimators=200, max_depth=20, min_samples_split=5,
            min_samples_leaf=2, random_state=42, n_jobs=-1
        ),
        'Gradient Boosting': GradientBoostingRegressor(
            n_estimators=200, max_depth=6, learning_rate=0.1,
            min_samples_split=5, random_state=42
        ),
        'XGBoost': xgb.XGBRegressor(
            n_estimators=300, max_depth=7, learning_rate=0.1,
            subsample=0.8, colsample_bytree=0.8, random_state=42,
            n_jobs=-1, verbosity=0
        ),
        'LightGBM': lgb.LGBMRegressor(
            n_estimators=300, max_depth=7, learning_rate=0.1,
            subsample=0.8, colsample_bytree=0.8, random_state=42,
            n_jobs=-1, verbose=-1
        ),
    }

    # --- 4.3 训练与评估 ---
    print("\n[4.3] 训练与评估模型...")
    model_results = {}

    for name, model in models.items():
        print(f"\n  训练 {name}...")

        # 选择是否使用标准化数据
        if name in ['Linear Regression', 'Ridge Regression', 'Lasso Regression']:
            model.fit(X_train_scaled, y_train)
            y_pred = model.predict(X_test_scaled)
            y_train_pred = model.predict(X_train_scaled)
        else:
            model.fit(X_train, y_train)
            y_pred = model.predict(X_test)
            y_train_pred = model.predict(X_train)

        # 计算指标
        train_r2 = r2_score(y_train, y_train_pred)
        test_r2 = r2_score(y_test, y_pred)
        test_rmse = np.sqrt(mean_squared_error(y_test, y_pred))
        test_mae = mean_absolute_error(y_test, y_pred)
        test_mape = np.mean(np.abs((y_test - y_pred) / y_test)) * 100

        model_results[name] = {
            'model': model,
            'train_r2': train_r2,
            'test_r2': test_r2,
            'test_rmse': test_rmse,
            'test_mae': test_mae,
            'test_mape': test_mape,
            'y_pred': y_pred,
        }

        print(f"    Train R²: {train_r2:.4f}")
        print(f"    Test  R²: {test_r2:.4f}")
        print(f"    Test RMSE: ${test_rmse:.2f}")
        print(f"    Test MAE: ${test_mae:.2f}")
        print(f"    Test MAPE: {test_mape:.2f}%")

    # --- 4.4 模型对比可视化 ---
    print("\n[4.4] 模型对比可视化...")

    # 模型性能对比表
    fig, axes = plt.subplots(2, 2, figsize=(18, 14))

    model_names = list(model_results.keys())
    r2_values = [model_results[n]['test_r2'] for n in model_names]
    rmse_values = [model_results[n]['test_rmse'] for n in model_names]
    mae_values = [model_results[n]['test_mae'] for n in model_names]
    mape_values = [model_results[n]['test_mape'] for n in model_names]

    colors = ['#FF5A5F', '#00A699', '#FC642D', '#7B0051', '#004B87', '#FFB400', '#8B5CF6']

    # R²对比
    sorted_idx = np.argsort(r2_values)
    axes[0, 0].barh([model_names[i] for i in sorted_idx], [r2_values[i] for i in sorted_idx],
                     color=[colors[i] for i in sorted_idx], alpha=0.8)
    axes[0, 0].set_title('Test R² Score Comparison', fontsize=14, fontweight='bold')
    axes[0, 0].set_xlabel('R² Score')
    for i, idx in enumerate(sorted_idx):
        axes[0, 0].text(r2_values[idx] + 0.005, i, f'{r2_values[idx]:.4f}', va='center', fontsize=10)

    # RMSE对比
    sorted_idx = np.argsort(rmse_values)
    axes[0, 1].barh([model_names[i] for i in sorted_idx], [rmse_values[i] for i in sorted_idx],
                     color=[colors[i] for i in sorted_idx], alpha=0.8)
    axes[0, 1].set_title('Test RMSE Comparison', fontsize=14, fontweight='bold')
    axes[0, 1].set_xlabel('RMSE ($)')
    for i, idx in enumerate(sorted_idx):
        axes[0, 1].text(rmse_values[idx] + 1, i, f'${rmse_values[idx]:.2f}', va='center', fontsize=10)

    # MAE对比
    sorted_idx = np.argsort(mae_values)
    axes[1, 0].barh([model_names[i] for i in sorted_idx], [mae_values[i] for i in sorted_idx],
                     color=[colors[i] for i in sorted_idx], alpha=0.8)
    axes[1, 0].set_title('Test MAE Comparison', fontsize=14, fontweight='bold')
    axes[1, 0].set_xlabel('MAE ($)')
    for i, idx in enumerate(sorted_idx):
        axes[1, 0].text(mae_values[idx] + 0.5, i, f'${mae_values[idx]:.2f}', va='center', fontsize=10)

    # MAPE对比
    sorted_idx = np.argsort(mape_values)
    axes[1, 1].barh([model_names[i] for i in sorted_idx], [mape_values[i] for i in sorted_idx],
                     color=[colors[i] for i in sorted_idx], alpha=0.8)
    axes[1, 1].set_title('Test MAPE Comparison', fontsize=14, fontweight='bold')
    axes[1, 1].set_xlabel('MAPE (%)')
    for i, idx in enumerate(sorted_idx):
        axes[1, 1].text(mape_values[idx] + 0.3, i, f'{mape_values[idx]:.1f}%', va='center', fontsize=10)

    plt.tight_layout()
    save_fig(fig, '09_model_comparison')

    # --- 4.5 最佳模型预测效果可视化 ---
    print("\n[4.5] 最佳模型预测效果可视化...")

    # 找到最佳模型
    best_model_name = max(model_results, key=lambda x: model_results[x]['test_r2'])
    best_result = model_results[best_model_name]
    print(f"  最佳模型: {best_model_name} (R²={best_result['test_r2']:.4f})")

    fig, axes = plt.subplots(1, 3, figsize=(18, 6))

    # 预测值 vs 真实值散点图
    axes[0].scatter(y_test, best_result['y_pred'], alpha=0.2, s=5, color='#FF5A5F')
    max_val = max(y_test.max(), best_result['y_pred'].max())
    axes[0].plot([0, max_val], [0, max_val], 'k--', linewidth=2, label='Perfect Prediction')
    axes[0].set_title(f'{best_model_name}: Predicted vs Actual', fontsize=14, fontweight='bold')
    axes[0].set_xlabel('Actual Price ($)', fontsize=12)
    axes[0].set_ylabel('Predicted Price ($)', fontsize=12)
    axes[0].legend()

    # 残差分布
    residuals = y_test.values - best_result['y_pred']
    axes[1].hist(residuals, bins=80, color='#00A699', alpha=0.8, edgecolor='white')
    axes[1].axvline(x=0, color='red', linestyle='--', linewidth=2)
    axes[1].set_title(f'{best_model_name}: Residual Distribution', fontsize=14, fontweight='bold')
    axes[1].set_xlabel('Residual ($)', fontsize=12)
    axes[1].set_ylabel('Frequency', fontsize=12)

    # 残差 vs 预测值
    axes[2].scatter(best_result['y_pred'], residuals, alpha=0.2, s=5, color='#FC642D')
    axes[2].axhline(y=0, color='red', linestyle='--', linewidth=2)
    axes[2].set_title(f'{best_model_name}: Residuals vs Predicted', fontsize=14, fontweight='bold')
    axes[2].set_xlabel('Predicted Price ($)', fontsize=12)
    axes[2].set_ylabel('Residual ($)', fontsize=12)

    plt.tight_layout()
    save_fig(fig, '10_best_model_predictions')

    # --- 4.6 特征重要性（基于最佳树模型） ---
    print("\n[4.6] 特征重要性分析...")

    # 使用XGBoost的特征重要性
    xgb_model = model_results['XGBoost']['model']
    importance = pd.Series(xgb_model.feature_importances_, index=feature_names).sort_values(ascending=False)

    fig, ax = plt.subplots(figsize=(14, 10))
    top_n = 25
    top_features = importance.head(top_n)
    ax.barh(range(top_n), top_features.values[::-1], color='#00A699', alpha=0.8)
    ax.set_yticks(range(top_n))
    ax.set_yticklabels(top_features.index[::-1], fontsize=10)
    ax.set_title(f'Top {top_n} Feature Importance (XGBoost)', fontsize=16, fontweight='bold')
    ax.set_xlabel('Importance', fontsize=12)
    plt.tight_layout()
    save_fig(fig, '11_feature_importance')

    results['feature_importance'] = [(f, float(v)) for f, v in importance.head(20).items()]

    # --- 4.7 学习曲线（训练集vs测试集R²） ---
    print("\n[4.7] 模型过拟合分析...")
    fig, ax = plt.subplots(figsize=(12, 6))

    x_pos = np.arange(len(model_names))
    train_r2_vals = [model_results[n]['train_r2'] for n in model_names]
    test_r2_vals = [model_results[n]['test_r2'] for n in model_names]

    width = 0.35
    ax.bar(x_pos - width/2, train_r2_vals, width, label='Train R²', color='#00A699', alpha=0.8)
    ax.bar(x_pos + width/2, test_r2_vals, width, label='Test R²', color='#FF5A5F', alpha=0.8)
    ax.set_xticks(x_pos)
    ax.set_xticklabels([n.replace(' ', '\n') for n in model_names], fontsize=9)
    ax.set_title('Train vs Test R² (Overfitting Analysis)', fontsize=14, fontweight='bold')
    ax.set_ylabel('R² Score', fontsize=12)
    ax.legend()
    ax.set_ylim(0, 1.05)

    # 添加差距标注
    for i, name in enumerate(model_names):
        gap = train_r2_vals[i] - test_r2_vals[i]
        ax.annotate(f'Gap: {gap:.3f}', xy=(i, max(train_r2_vals[i], test_r2_vals[i]) + 0.02),
                    ha='center', fontsize=8, color='red')

    plt.tight_layout()
    save_fig(fig, '12_overfitting_analysis')

    # 保存模型结果
    results['model_comparison'] = {}
    for name, res in model_results.items():
        results['model_comparison'][name] = {
            'train_r2': float(res['train_r2']),
            'test_r2': float(res['test_r2']),
            'test_rmse': float(res['test_rmse']),
            'test_mae': float(res['test_mae']),
            'test_mape': float(res['test_mape']),
        }
    results['best_model'] = best_model_name

    return model_results, best_model_name


# ============================================================
# 第五部分：总结与结论
# ============================================================
def generate_summary():
    """生成分析总结"""
    print("\n" + "=" * 60)
    print("第五部分：分析总结")
    print("=" * 60)

    print(f"\n数据集: Airbnb房源数据")
    print(f"清洗后样本数: {results['cleaned_data']['rows']}")
    print(f"特征数: {results['feature_engineering']['total_features']}")
    print(f"\n价格范围: ${results['cleaned_data']['price_range'][0]:.0f} - ${results['cleaned_data']['price_range'][1]:.0f}")
    print(f"平均价格: ${results['cleaned_data']['price_mean']:.2f}")
    print(f"价格中位数: ${results['cleaned_data']['price_median']:.2f}")

    print(f"\n最佳模型: {results['best_model']}")
    best = results['model_comparison'][results['best_model']]
    print(f"  Test R²: {best['test_r2']:.4f}")
    print(f"  Test RMSE: ${best['test_rmse']:.2f}")
    print(f"  Test MAE: ${best['test_mae']:.2f}")
    print(f"  Test MAPE: {best['test_mape']:.2f}%")

    print(f"\n与价格相关性最高的前5个特征:")
    for feat, corr in results['feature_engineering']['top_correlated'][:5]:
        print(f"  {feat}: {corr:.4f}")

    print(f"\nXGBoost特征重要性前5:")
    for feat, imp in results['feature_importance'][:5]:
        print(f"  {feat}: {imp:.4f}")

    # 保存结果到JSON
    results_path = os.path.join(OUTPUT_DIR, 'analysis_results.json')
    with open(results_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n分析结果已保存到: {results_path}")


# ============================================================
# 主函数
# ============================================================
if __name__ == '__main__':
    # 第一步：数据读取与清洗
    df = load_and_clean_data()

    # 第二步：EDA
    df = eda(df)

    # 第三步：特征工程
    X, y, feature_names = feature_engineering(df)

    # 第四步：建模与评估
    model_results, best_model_name = build_models(X, y, feature_names)

    # 第五步：总结
    generate_summary()

    print("\n" + "=" * 60)
    print("全部分析完成！")
    print("=" * 60)
