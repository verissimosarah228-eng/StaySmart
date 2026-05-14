#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
房价预测模块 (Price Predictor Module)
=====================================
基于 analysis_results.json 中的统计数据和 listings.csv 数据，
使用区域均价 + 特征加权的方式估算房源价格。

功能：
1. 加载分析结果和房源数据
2. 根据房东输入的房源特征预测价格
3. 与同区域同类房源进行对比分析
4. 给出定价建议
"""

import pandas as pd
import numpy as np
import json
import os

# ===================== 路径配置 =====================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LISTINGS_PATH = os.path.join(BASE_DIR, 'listings.csv')
ANALYSIS_PATH = os.path.join(BASE_DIR, 'analysis_results.json')


class PricePredictor:
    """房价预测器：基于区域均价和特征加权进行价格估算"""

    def __init__(self):
        """初始化预测器，加载数据和统计信息"""
        self.listings_df = None
        self.analysis_results = None
        self.district_stats = None
        self.room_type_stats = None
        self._load_data()

    def _load_data(self):
        """加载房源数据和分析结果"""
        # 加载分析结果
        try:
            with open(ANALYSIS_PATH, 'r', encoding='utf-8') as f:
                self.analysis_results = json.load(f)
            self.district_stats = self.analysis_results.get('district_stats', {})
            self.room_type_stats = self.analysis_results.get('room_type_stats', {})
            print(f"[PricePredictor] 成功加载分析结果，包含 {len(self.district_stats)} 个区域统计")
        except Exception as e:
            print(f"[PricePredictor] 加载分析结果失败: {e}")
            self.analysis_results = {}
            self.district_stats = {}
            self.room_type_stats = {}

        # 加载房源数据（只读取需要的列以节省内存）
        try:
            usecols = [
                'id', 'name', 'price', 'neighbourhood_group_cleansed',
                'room_type', 'accommodates', 'bathrooms', 'bedrooms', 'beds',
                'amenities', 'review_scores_rating', 'number_of_reviews',
                'picture_url', 'latitude', 'longitude', 'property_type',
                'cleaning_fee', 'security_deposit', 'guests_included',
                'extra_people', 'minimum_nights', 'instant_bookable',
                'host_is_superhost', 'description', 'summary',
                'neighbourhood_cleansed'
            ]
            self.listings_df = pd.read_csv(LISTINGS_PATH, usecols=usecols, low_memory=False)

            # 清洗价格列：去除$符号和逗号，转为浮点数
            self.listings_df['price'] = pd.to_numeric(
                self.listings_df['price'].astype(str).str.replace(r'[$,]', '', regex=True),
                errors='coerce'
            )

            # 清洗其他金额列
            for col in ['cleaning_fee', 'security_deposit', 'extra_people', 'guests_included']:
                if col in self.listings_df.columns:
                    self.listings_df[col] = pd.to_numeric(
                        self.listings_df[col].astype(str).str.replace(r'[$,]', '', regex=True),
                        errors='coerce'
                    )

            # 去除价格为空的记录
            self.listings_df = self.listings_df.dropna(subset=['price'])

            print(f"[PricePredictor] 成功加载 {len(self.listings_df)} 条房源数据")
        except Exception as e:
            print(f"[PricePredictor] 加载房源数据失败: {e}")
            self.listings_df = pd.DataFrame()

    def predict_price(self, district, room_type, accommodates, bedrooms,
                      bathrooms, amenities_list=None, beds=None):
        """
        预测房源价格

        参数：
            district: 区域名称 (neighbourhood_group_cleansed)
            room_type: 房型 (Entire home/apt, Private room, Shared room)
            accommodates: 容纳人数
            bedrooms: 卧室数
            bathrooms: 浴室数
            amenities_list: 设施列表 (list)
            beds: 床位数（可选）

        返回：
            dict: 包含预测价格、对比分析和定价建议的字典
        """
        # 默认床位数等于卧室数
        if beds is None:
            beds = max(1, bedrooms)

        # 默认设施列表
        if amenities_list is None:
            amenities_list = []

        # 1. 获取区域基准价格
        district_avg = self.district_stats.get(district, 0)
        if district_avg == 0:
            # 如果找不到精确区域，使用全局均价
            district_avg = self.analysis_results.get('cleaned_data', {}).get('price_mean', 84.1)

        # 2. 获取房型系数
        room_type_mean = self.room_type_stats.get('mean', {})
        global_mean = self.analysis_results.get('cleaned_data', {}).get('price_mean', 84.1)
        room_type_avg = room_type_mean.get(room_type, global_mean)
        room_type_ratio = room_type_avg / global_mean if global_mean > 0 else 1.0

        # 3. 计算特征调整系数
        # 基于分析结果中的特征相关性
        # accommodates 相关性: 0.622, bedrooms: 0.570, bathrooms: 0.342
        feature_adjustments = 0.0

        # 容纳人数调整（相对于平均值2.5人）
        avg_accommodates = 2.5
        if accommodates > avg_accommodates:
            feature_adjustments += (accommodates - avg_accommodates) * 0.15 * district_avg
        elif accommodates < avg_accommodates:
            feature_adjustments += (accommodates - avg_accommodates) * 0.10 * district_avg

        # 卧室数调整
        avg_bedrooms = 1.2
        if bedrooms > avg_bedrooms:
            feature_adjustments += (bedrooms - avg_bedrooms) * 0.12 * district_avg
        elif bedrooms < avg_bedrooms:
            feature_adjustments += (bedrooms - avg_bedrooms) * 0.08 * district_avg

        # 浴室数调整
        avg_bathrooms = 1.0
        if bathrooms > avg_bathrooms:
            feature_adjustments += (bathrooms - avg_bathrooms) * 0.08 * district_avg
        elif bathrooms < avg_bathrooms:
            feature_adjustments += (bathrooms - avg_bathrooms) * 0.05 * district_avg

        # 设施加分（基于top amenities的权重）
        top_amenities = [a[0] for a in self.analysis_results.get('top_amenities', [])]
        amenity_bonus = 0
        amenity_weights = {
            'Air conditioning': 5.0, 'Pool': 8.0, 'Hot tub': 6.0,
            'Gym': 4.0, 'Parking': 3.0, 'Kitchen': 2.0,
            'Washer': 1.5, 'Dryer': 1.5, 'TV': 1.0,
            'Wireless Internet': 1.0, 'Elevator in building': 2.0,
            'Doorman': 3.0, 'Pets allowed': 1.0, 'Smoking allowed': -1.0
        }
        for amenity in amenities_list:
            # 模糊匹配设施名称
            for key, weight in amenity_weights.items():
                if key.lower() in amenity.lower():
                    amenity_bonus += weight
                    break
            # 额外检查是否是top amenity
            for top in top_amenities:
                if top.lower() in amenity.lower() and top not in amenity_weights:
                    amenity_bonus += 0.5
                    break

        # 4. 计算最终预测价格
        predicted_price = (district_avg * room_type_ratio + feature_adjustments + amenity_bonus)
        predicted_price = max(9.0, round(predicted_price, 2))  # 最低价格9美元

        # 5. 获取同区域同类房源的统计数据用于对比
        comparison = self._get_comparison_data(district, room_type, predicted_price)

        # 6. 生成定价建议
        pricing_advice = self._generate_pricing_advice(predicted_price, comparison)

        return {
            'predicted_price': predicted_price,
            'district_avg': round(district_avg, 2),
            'room_type_avg': round(room_type_avg, 2),
            'comparison': comparison,
            'pricing_advice': pricing_advice,
            'input_features': {
                'district': district,
                'room_type': room_type,
                'accommodates': accommodates,
                'bedrooms': bedrooms,
                'bathrooms': bathrooms,
                'beds': beds,
                'amenities_count': len(amenities_list)
            }
        }

    def _get_comparison_data(self, district, room_type, predicted_price):
        """
        获取同区域同类房源的对比数据

        参数：
            district: 区域名称
            room_type: 房型
            predicted_price: 预测价格

        返回：
            dict: 对比统计数据
        """
        if self.listings_df.empty:
            return {
                'district_count': 0,
                'district_price_range': [0, 0],
                'district_median': 0,
                'same_type_count': 0,
                'same_type_avg': 0,
                'same_type_median': 0,
                'price_percentile': 50
            }

        # 同区域房源
        district_listings = self.listings_df[
            self.listings_df['neighbourhood_group_cleansed'] == district
        ]

        # 同区域同类房源
        same_type_listings = district_listings[
            district_listings['room_type'] == room_type
        ]

        # 计算价格百分位
        if not district_listings.empty:
            percentile = (district_listings['price'] < predicted_price).sum() / len(district_listings) * 100
        else:
            percentile = 50

        return {
            'district_count': len(district_listings),
            'district_price_range': [
                round(float(district_listings['price'].min()), 2) if not district_listings.empty else 0,
                round(float(district_listings['price'].max()), 2) if not district_listings.empty else 0
            ],
            'district_median': round(float(district_listings['price'].median()), 2) if not district_listings.empty else 0,
            'same_type_count': len(same_type_listings),
            'same_type_avg': round(float(same_type_listings['price'].mean()), 2) if not same_type_listings.empty else 0,
            'same_type_median': round(float(same_type_listings['price'].median()), 2) if not same_type_listings.empty else 0,
            'price_percentile': round(percentile, 1)
        }

    def _generate_pricing_advice(self, predicted_price, comparison):
        """
        生成定价建议

        参数：
            predicted_price: 预测价格
            comparison: 对比数据

        返回：
            dict: 定价建议
        """
        advice = {
            'level': 'neutral',  # low, neutral, high
            'messages': [],
            'suggested_min': 0,
            'suggested_max': 0,
            'suggested_optimal': 0
        }

        district_median = comparison.get('district_median', 0)
        same_type_avg = comparison.get('same_type_avg', 0)
        percentile = comparison.get('price_percentile', 50)

        # 计算建议价格范围
        if same_type_avg > 0:
            advice['suggested_optimal'] = round(same_type_avg, 2)
            advice['suggested_min'] = round(same_type_avg * 0.8, 2)
            advice['suggested_max'] = round(same_type_avg * 1.2, 2)
        elif district_median > 0:
            advice['suggested_optimal'] = round(district_median, 2)
            advice['suggested_min'] = round(district_median * 0.8, 2)
            advice['suggested_max'] = round(district_median * 1.2, 2)

        # 与区域均价对比
        if district_median > 0:
            diff_pct = (predicted_price - district_median) / district_median * 100
            if diff_pct < -15:
                advice['level'] = 'low'
                advice['messages'].append(
                    f"您的定价低于区域均价 {abs(diff_pct):.1f}%，建议适当提高价格以增加收入。"
                )
            elif diff_pct > 15:
                advice['level'] = 'high'
                advice['messages'].append(
                    f"您的定价高于区域均价 {diff_pct:.1f}%，可能影响竞争力，建议适当调整。"
                )
            else:
                advice['messages'].append(
                    f"您的定价与区域均价接近（偏差 {diff_pct:+.1f}%），定价合理。"
                )

        # 与同类房源对比
        if same_type_avg > 0:
            diff_pct = (predicted_price - same_type_avg) / same_type_avg * 100
            advice['messages'].append(
                f"同区域同类房源平均价格为 ${same_type_avg:.0f}/晚，"
                f"您的定价{'偏低' if diff_pct < -5 else '偏高' if diff_pct > 5 else '适中'}。"
            )

        # 百分位建议
        if percentile < 25:
            advice['messages'].append(
                f"您的定价处于区域低价位区间（前 {percentile:.0f}%），适合快速获取订单。"
            )
        elif percentile > 75:
            advice['messages'].append(
                f"您的定价处于区域高价位区间（前 {percentile:.0f}%），需确保房源品质匹配。"
            )
        else:
            advice['messages'].append(
                f"您的定价处于区域中等价位区间（前 {percentile:.0f}%），性价比较好。"
            )

        # 竞争力提示
        if comparison.get('same_type_count', 0) > 0:
            advice['messages'].append(
                f"同区域同类房源共 {comparison['same_type_count']} 套，市场竞争{'激烈' if comparison['same_type_count'] > 500 else '适中' if comparison['same_type_count'] > 100 else '较小'}。"
            )

        return advice

    def get_available_districts(self):
        """获取所有可用区域列表"""
        if self.listings_df.empty:
            return list(self.district_stats.keys())
        districts = self.listings_df['neighbourhood_group_cleansed'].dropna().unique().tolist()
        return sorted(districts)

    def get_available_room_types(self):
        """获取所有可用房型列表"""
        if self.listings_df.empty:
            return list(self.room_type_stats.get('mean', {}).keys())
        room_types = self.listings_df['room_type'].dropna().unique().tolist()
        return sorted(room_types)

    def get_common_amenities(self, top_n=20):
        """获取常见设施列表"""
        return [a[0] for a in self.analysis_results.get('top_amenities', [])[:top_n]]


# ===================== 全局实例（延迟加载） =====================
_predictor_instance = None


def get_predictor():
    """获取全局预测器实例（单例模式）"""
    global _predictor_instance
    if _predictor_instance is None:
        _predictor_instance = PricePredictor()
    return _predictor_instance


# ===================== 测试代码 =====================
if __name__ == '__main__':
    predictor = get_predictor()

    # 测试预测
    result = predictor.predict_price(
        district='Eixample',
        room_type='Entire home/apt',
        accommodates=4,
        bedrooms=2,
        bathrooms=1,
        amenities_list=['Kitchen', 'Washer', 'Air conditioning', 'TV', 'Wireless Internet']
    )

    print("\n===== 房价预测结果 =====")
    print(f"预测价格: ${result['predicted_price']}/晚")
    print(f"区域均价: ${result['district_avg']}/晚")
    print(f"房型均价: ${result['room_type_avg']}/晚")
    print(f"\n对比数据:")
    for k, v in result['comparison'].items():
        print(f"  {k}: {v}")
    print(f"\n定价建议:")
    for msg in result['pricing_advice']['messages']:
        print(f"  - {msg}")
