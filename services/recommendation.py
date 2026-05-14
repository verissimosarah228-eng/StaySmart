#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
房源推荐模块 (Recommendation Module)
=====================================
基于内容的推荐系统，使用余弦相似度匹配用户偏好与房源特征。

功能：
1. 基于用户偏好过滤房源（区域、价格、房型、容纳人数、卧室数）
2. 基于内容的推荐（余弦相似度）
3. 协同过滤推荐（基于特征相似度的简化版）
4. 返回排序后的推荐列表
"""

import pandas as pd
import numpy as np
import json
import os
from collections import Counter

# ===================== 路径配置 =====================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LISTINGS_PATH = os.path.join(BASE_DIR, 'listings.csv')
ANALYSIS_PATH = os.path.join(BASE_DIR, 'analysis_results.json')


class RecommendationEngine:
    """房源推荐引擎：基于内容的过滤 + 协同过滤（简化版）"""

    def __init__(self):
        """初始化推荐引擎，加载数据"""
        self.listings_df = None
        self.analysis_results = None
        self.feature_matrix = None
        self.feature_columns = []
        self._load_data()

    def _load_data(self):
        """加载房源数据和分析结果"""
        # 加载分析结果
        try:
            with open(ANALYSIS_PATH, 'r', encoding='utf-8') as f:
                self.analysis_results = json.load(f)
            print(f"[RecommendationEngine] 成功加载分析结果")
        except Exception as e:
            print(f"[RecommendationEngine] 加载分析结果失败: {e}")
            self.analysis_results = {}

        # 加载房源数据
        try:
            usecols = [
                'id', 'name', 'price', 'neighbourhood_group_cleansed',
                'neighbourhood_cleansed', 'room_type', 'accommodates',
                'bathrooms', 'bedrooms', 'beds', 'amenities',
                'review_scores_rating', 'number_of_reviews',
                'picture_url', 'latitude', 'longitude', 'property_type',
                'host_is_superhost', 'description', 'summary',
                'host_name', 'host_since', 'instant_bookable',
                'review_scores_accuracy', 'review_scores_cleanliness',
                'review_scores_checkin', 'review_scores_communication',
                'review_scores_location', 'review_scores_value',
                'reviews_per_month', 'cleaning_fee', 'security_deposit'
            ]
            self.listings_df = pd.read_csv(LISTINGS_PATH, usecols=usecols, low_memory=False)

            # 清洗价格列
            self.listings_df['price'] = pd.to_numeric(
                self.listings_df['price'].astype(str).str.replace(r'[$,]', '', regex=True),
                errors='coerce'
            )

            # 清洗其他金额列
            for col in ['cleaning_fee', 'security_deposit']:
                if col in self.listings_df.columns:
                    self.listings_df[col] = pd.to_numeric(
                        self.listings_df[col].astype(str).str.replace(r'[$,]', '', regex=True),
                        errors='coerce'
                    )

            # 去除价格为空的记录
            self.listings_df = self.listings_df.dropna(subset=['price'])

            # 填充数值列的空值
            numeric_cols = ['accommodates', 'bathrooms', 'bedrooms', 'beds',
                           'review_scores_rating', 'number_of_reviews']
            for col in numeric_cols:
                if col in self.listings_df.columns:
                    self.listings_df[col] = pd.to_numeric(self.listings_df[col], errors='coerce')
                    self.listings_df[col] = self.listings_df[col].fillna(
                        self.listings_df[col].median()
                    )

            # 构建特征矩阵
            self._build_feature_matrix()

            print(f"[RecommendationEngine] 成功加载 {len(self.listings_df)} 条房源数据")
        except Exception as e:
            print(f"[RecommendationEngine] 加载房源数据失败: {e}")
            self.listings_df = pd.DataFrame()

    def _build_feature_matrix(self):
        """
        构建房源特征矩阵，用于余弦相似度计算。
        特征包括：数值特征（标准化）+ 类别特征（独热编码）+ 设施特征
        """
        if self.listings_df.empty:
            return

        # 1. 数值特征（标准化到0-1）
        numeric_features = ['accommodates', 'bathrooms', 'bedrooms', 'beds',
                           'review_scores_rating', 'number_of_reviews']
        for col in numeric_features:
            if col in self.listings_df.columns:
                min_val = self.listings_df[col].min()
                max_val = self.listings_df[col].max()
                if max_val > min_val:
                    self.listings_df[f'{col}_norm'] = (
                        (self.listings_df[col] - min_val) / (max_val - min_val)
                    )
                else:
                    self.listings_df[f'{col}_norm'] = 0.5

        # 2. 区域独热编码
        districts = self.listings_df['neighbourhood_group_cleansed'].dropna().unique()
        for district in districts:
            self.listings_df[f'district_{district}'] = (
                self.listings_df['neighbourhood_group_cleansed'] == district
            ).astype(float)

        # 3. 房型独热编码
        room_types = self.listings_df['room_type'].dropna().unique()
        for rt in room_types:
            self.listings_df[f'roomtype_{rt}'] = (
                self.listings_df['room_type'] == rt
            ).astype(float)

        # 4. 设施特征（提取top设施）
        top_amenities = [a[0] for a in self.analysis_results.get('top_amenities', [])[:15]]
        for amenity in top_amenities:
            self.listings_df[f'amenity_{amenity.replace(" ", "_").replace("/", "_")}'] = (
                self.listings_df['amenities']
                .fillna('')
                .str.contains(amenity, case=False, na=False)
            ).astype(float)

        # 5. 超级房东标记
        self.listings_df['is_superhost'] = (
            self.listings_df['host_is_superhost'] == 't'
        ).astype(float)

        # 构建特征列列表
        self.feature_columns = (
            [f'{col}_norm' for col in numeric_features if f'{col}_norm' in self.listings_df.columns] +
            [f'district_{d}' for d in districts] +
            [f'roomtype_{rt}' for rt in room_types] +
            [f'amenity_{a.replace(" ", "_").replace("/", "_")}' for a in top_amenities] +
            ['is_superhost']
        )

        # 构建特征矩阵
        self.feature_matrix = self.listings_df[self.feature_columns].values.astype(float)

        print(f"[RecommendationEngine] 特征矩阵构建完成，维度: {self.feature_matrix.shape}")

    def _cosine_similarity(self, vec_a, vec_b):
        """
        计算两个向量的余弦相似度

        参数：
            vec_a: 向量A (numpy array)
            vec_b: 向量B (numpy array 或 2D array)

        返回：
            float 或 numpy array: 余弦相似度
        """
        if vec_b.ndim == 1:
            dot = np.dot(vec_a, vec_b)
            norm_a = np.linalg.norm(vec_a)
            norm_b = np.linalg.norm(vec_b)
            if norm_a == 0 or norm_b == 0:
                return 0.0
            return float(dot / (norm_a * norm_b))
        else:
            # 批量计算
            dot = vec_b @ vec_a
            norm_a = np.linalg.norm(vec_a)
            norms_b = np.linalg.norm(vec_b, axis=1)
            norms_b[norms_b == 0] = 1  # 避免除以零
            if norm_a == 0:
                return np.zeros(len(vec_b))
            return dot / (norm_a * norms_b)

    def _build_user_preference_vector(self, preferences):
        """
        根据用户偏好构建特征向量

        参数：
            preferences: dict, 用户偏好字典

        返回：
            numpy array: 用户偏好特征向量
        """
        vec = np.zeros(len(self.feature_columns))

        for i, col in enumerate(self.feature_columns):
            if col == 'accommodates_norm':
                # 映射容纳人数到0-1范围（假设1-16人）
                vec[i] = min(1.0, max(0.0, (preferences.get('accommodates', 2) - 1) / 15))
            elif col == 'bathrooms_norm':
                vec[i] = min(1.0, max(0.0, (preferences.get('bathrooms', 1) - 0.5) / 4.5))
            elif col == 'bedrooms_norm':
                vec[i] = min(1.0, max(0.0, (preferences.get('bedrooms', 1) - 0) / 5))
            elif col == 'beds_norm':
                vec[i] = min(1.0, max(0.0, (preferences.get('bedrooms', 1) - 0) / 5))
            elif col == 'review_scores_rating_norm':
                # 用户期望高评分
                vec[i] = 0.9  # 偏好高评分房源
            elif col == 'number_of_reviews_norm':
                vec[i] = 0.5  # 评论数不特别偏好
            elif col.startswith('district_'):
                district_name = col.replace('district_', '')
                vec[i] = 1.0 if preferences.get('district') == district_name else 0.0
            elif col.startswith('roomtype_'):
                room_type_name = col.replace('roomtype_', '')
                vec[i] = 1.0 if preferences.get('room_type') == room_type_name else 0.0
            elif col.startswith('amenity_'):
                # 设施特征默认给0.5的权重（用户没有明确偏好）
                vec[i] = 0.5
            elif col == 'is_superhost':
                vec[i] = 0.7  # 偏好超级房东

        return vec

    def filter_listings(self, district=None, price_min=None, price_max=None,
                        room_type=None, accommodates=None, bedrooms=None):
        """
        基于用户偏好过滤房源

        参数：
            district: 区域名称（可选）
            price_min: 最低价格（可选）
            price_max: 最高价格（可选）
            room_type: 房型（可选）
            accommodates: 最少容纳人数（可选）
            bedrooms: 最少卧室数（可选）

        返回：
            DataFrame: 过滤后的房源数据
        """
        if self.listings_df.empty:
            return pd.DataFrame()

        df = self.listings_df.copy()

        # 区域过滤
        if district and district != 'all':
            df = df[df['neighbourhood_group_cleansed'] == district]

        # 价格范围过滤
        if price_min is not None and price_min > 0:
            df = df[df['price'] >= price_min]
        if price_max is not None and price_max > 0:
            df = df[df['price'] <= price_max]

        # 房型过滤
        if room_type and room_type != 'all':
            df = df[df['room_type'] == room_type]

        # 容纳人数过滤
        if accommodates is not None and accommodates > 0:
            df = df[df['accommodates'] >= accommodates]

        # 卧室数过滤
        if bedrooms is not None and bedrooms > 0:
            df = df[df['bedrooms'] >= bedrooms]

        return df

    def recommend_by_content(self, preferences, top_n=20):
        """
        基于内容的推荐：计算用户偏好与房源的余弦相似度

        参数：
            preferences: dict, 用户偏好
            top_n: int, 返回的推荐数量

        返回：
            list: 推荐房源列表（按相似度排序）
        """
        # 1. 过滤房源
        filtered = self.filter_listings(
            district=preferences.get('district'),
            price_min=preferences.get('price_min'),
            price_max=preferences.get('price_max'),
            room_type=preferences.get('room_type'),
            accommodates=preferences.get('accommodates'),
            bedrooms=preferences.get('bedrooms')
        )

        if filtered.empty:
            return []

        # 2. 构建用户偏好向量
        user_vec = self._build_user_preference_vector(preferences)

        # 3. 获取过滤后房源的特征向量
        filtered_indices = filtered.index.tolist()
        filtered_features = self.feature_matrix[filtered_indices]

        # 4. 计算余弦相似度
        similarities = self._cosine_similarity(user_vec, filtered_features)

        # 5. 排序并返回top_n结果
        filtered = filtered.copy()
        filtered['similarity_score'] = similarities

        # 综合评分 = 相似度 * 0.7 + 评分归一化 * 0.3
        if 'review_scores_rating' in filtered.columns:
            max_rating = filtered['review_scores_rating'].max()
            if max_rating > 0:
                filtered['combined_score'] = (
                    filtered['similarity_score'] * 0.7 +
                    (filtered['review_scores_rating'] / max_rating) * 0.3
                )
            else:
                filtered['combined_score'] = filtered['similarity_score']
        else:
            filtered['combined_score'] = filtered['similarity_score']

        # 按综合评分排序
        results = filtered.sort_values('combined_score', ascending=False).head(top_n)

        return self._format_results(results, 'content')

    def recommend_by_collaborative(self, preferences, top_n=20):
        """
        协同过滤推荐（简化版）：基于特征相似度找到相似房源

        原理：找到与用户偏好最匹配的"种子房源"，然后推荐与种子房源
        特征相似的其他房源（即"喜欢这个房源的人也喜欢..."）

        参数：
            preferences: dict, 用户偏好
            top_n: int, 返回的推荐数量

        返回：
            list: 推荐房源列表
        """
        # 1. 先用基于内容的推荐找到种子房源
        seed_results = self.recommend_by_content(preferences, top_n=5)
        if not seed_results:
            return []

        # 2. 获取种子房源的特征向量
        seed_ids = [r['id'] for r in seed_results]
        seed_mask = self.listings_df['id'].isin(seed_ids)
        seed_features = self.feature_matrix[seed_mask]

        # 3. 计算种子房源的平均特征向量
        avg_seed_vec = np.mean(seed_features, axis=0)

        # 4. 排除已选中的种子房源，计算所有房源与种子平均向量的相似度
        all_features = self.feature_matrix.copy()
        similarities = self._cosine_similarity(avg_seed_vec, all_features)

        # 5. 排除种子房源
        exclude_mask = ~self.listings_df['id'].isin(seed_ids)
        self.listings_df['_cf_sim'] = similarities
        filtered = self.listings_df[exclude_mask].copy()

        # 6. 按相似度排序
        results = filtered.sort_values('_cf_sim', ascending=False).head(top_n)

        # 清理临时列
        if '_cf_sim' in self.listings_df.columns:
            self.listings_df.drop('_cf_sim', axis=1, inplace=True)

        return self._format_results(results, 'collaborative')

    def recommend_hybrid(self, preferences, top_n=20):
        """
        混合推荐：结合基于内容的推荐和协同过滤推荐

        参数：
            preferences: dict, 用户偏好
            top_n: int, 返回的推荐数量

        返回：
            list: 推荐房源列表
        """
        # 获取两种推荐结果
        content_results = self.recommend_by_content(preferences, top_n=top_n * 2)
        collab_results = self.recommend_by_collaborative(preferences, top_n=top_n * 2)

        # 合并结果并去重
        seen_ids = set()
        merged = []

        for r in content_results:
            if r['id'] not in seen_ids:
                r['recommend_type'] = 'content'
                merged.append(r)
                seen_ids.add(r['id'])

        for r in collab_results:
            if r['id'] not in seen_ids:
                r['recommend_type'] = 'collaborative'
                merged.append(r)
                seen_ids.add(r['id'])

        # 按综合评分排序
        merged.sort(key=lambda x: x.get('combined_score', 0), reverse=True)

        return merged[:top_n]

    def _format_results(self, df, recommend_type='content'):
        """
        格式化推荐结果为字典列表

        参数：
            df: DataFrame, 推荐结果
            recommend_type: str, 推荐类型

        返回：
            list: 格式化后的推荐结果
        """
        results = []
        for _, row in df.iterrows():
            # 处理图片URL
            picture_url = row.get('picture_url', '')
            if pd.isna(picture_url) or not picture_url:
                picture_url = 'https://via.placeholder.com/400x300?text=No+Image'

            # 处理描述
            description = row.get('description', '')
            if pd.isna(description):
                description = row.get('summary', '暂无描述')
            if pd.isna(description):
                description = '暂无描述'
            # 截断过长的描述
            if len(str(description)) > 200:
                description = str(description)[:200] + '...'

            result = {
                'id': int(row['id']),
                'name': row.get('name', '未命名房源') if not pd.isna(row.get('name')) else '未命名房源',
                'price': float(row['price']),
                'district': row.get('neighbourhood_group_cleansed', '未知区域'),
                'neighbourhood': row.get('neighbourhood_cleansed', ''),
                'room_type': row.get('room_type', '未知房型'),
                'accommodates': int(row.get('accommodates', 0)),
                'bedrooms': int(row.get('bedrooms', 0)),
                'bathrooms': float(row.get('bathrooms', 0)),
                'beds': int(row.get('beds', 0)),
                'rating': float(row.get('review_scores_rating', 0)),
                'reviews_count': int(row.get('number_of_reviews', 0)),
                'picture_url': picture_url,
                'description': description,
                'is_superhost': row.get('host_is_superhost') == 't',
                'host_name': row.get('host_name', '') if not pd.isna(row.get('host_name')) else '',
                'latitude': float(row.get('latitude', 0)),
                'longitude': float(row.get('longitude', 0)),
                'property_type': row.get('property_type', '') if not pd.isna(row.get('property_type')) else '',
                'recommend_type': recommend_type,
                'similarity_score': float(row.get('similarity_score', 0)),
                'combined_score': float(row.get('combined_score', 0)),
            }
            results.append(result)

        return results

    def get_listing_detail(self, listing_id):
        """
        获取房源详情

        参数：
            listing_id: int, 房源ID

        返回：
            dict: 房源详情
        """
        if self.listings_df.empty:
            return None

        row = self.listings_df[self.listings_df['id'] == listing_id]
        if row.empty:
            return None

        row = row.iloc[0]

        # 处理图片URL
        picture_url = row.get('picture_url', '')
        if pd.isna(picture_url) or not picture_url:
            picture_url = 'https://via.placeholder.com/400x300?text=No+Image'

        # 处理设施列表
        amenities_str = row.get('amenities', '')
        if pd.isna(amenities_str):
            amenities_list = []
        else:
            # 解析设施字符串（格式: "{amenity1, amenity2, ...}"）
            amenities_str = str(amenities_str).strip('{}').strip('"')
            amenities_list = [a.strip().strip('"') for a in amenities_str.split(',')]

        # 处理描述
        description = row.get('description', '')
        if pd.isna(description):
            description = row.get('summary', '暂无描述')
        if pd.isna(description):
            description = '暂无描述'

        # 获取相似房源
        similar = self._get_similar_listings(listing_id, top_n=6)

        return {
            'id': int(row['id']),
            'name': row.get('name', '未命名房源') if not pd.isna(row.get('name')) else '未命名房源',
            'price': float(row['price']),
            'district': row.get('neighbourhood_group_cleansed', '未知区域'),
            'neighbourhood': row.get('neighbourhood_cleansed', ''),
            'room_type': row.get('room_type', '未知房型'),
            'accommodates': int(row.get('accommodates', 0)),
            'bedrooms': int(row.get('bedrooms', 0)),
            'bathrooms': float(row.get('bathrooms', 0)),
            'beds': int(row.get('beds', 0)),
            'rating': float(row.get('review_scores_rating', 0)),
            'reviews_count': int(row.get('number_of_reviews', 0)),
            'picture_url': picture_url,
            'description': description,
            'amenities': amenities_list,
            'is_superhost': row.get('host_is_superhost') == 't',
            'host_name': row.get('host_name', '') if not pd.isna(row.get('host_name')) else '',
            'latitude': float(row.get('latitude', 0)),
            'longitude': float(row.get('longitude', 0)),
            'property_type': row.get('property_type', '') if not pd.isna(row.get('property_type')) else '',
            'instant_bookable': row.get('instant_bookable') == 't',
            'cleaning_fee': float(row.get('cleaning_fee', 0)) if not pd.isna(row.get('cleaning_fee')) else 0,
            'security_deposit': float(row.get('security_deposit', 0)) if not pd.isna(row.get('security_deposit')) else 0,
            'review_scores_accuracy': float(row.get('review_scores_accuracy', 0)) if not pd.isna(row.get('review_scores_accuracy')) else 0,
            'review_scores_cleanliness': float(row.get('review_scores_cleanliness', 0)) if not pd.isna(row.get('review_scores_cleanliness')) else 0,
            'review_scores_checkin': float(row.get('review_scores_checkin', 0)) if not pd.isna(row.get('review_scores_checkin')) else 0,
            'review_scores_communication': float(row.get('review_scores_communication', 0)) if not pd.isna(row.get('review_scores_communication')) else 0,
            'review_scores_location': float(row.get('review_scores_location', 0)) if not pd.isna(row.get('review_scores_location')) else 0,
            'review_scores_value': float(row.get('review_scores_value', 0)) if not pd.isna(row.get('review_scores_value')) else 0,
            'reviews_per_month': float(row.get('reviews_per_month', 0)) if not pd.isna(row.get('reviews_per_month')) else 0,
            'similar_listings': similar
        }

    def _get_similar_listings(self, listing_id, top_n=6):
        """获取与指定房源相似的其他房源"""
        if self.listings_df.empty or self.feature_matrix is None:
            return []

        idx = self.listings_df.index[self.listings_df['id'] == listing_id]
        if len(idx) == 0:
            return []

        target_vec = self.feature_matrix[idx[0]]
        similarities = self._cosine_similarity(target_vec, self.feature_matrix)

        # 排除自身
        self.listings_df['_sim'] = similarities
        similar = self.listings_df[self.listings_df['id'] != listing_id].nlargest(top_n, '_sim')
        self.listings_df.drop('_sim', axis=1, inplace=True)

        results = []
        for _, row in similar.iterrows():
            picture_url = row.get('picture_url', '')
            if pd.isna(picture_url) or not picture_url:
                picture_url = 'https://via.placeholder.com/400x300?text=No+Image'

            results.append({
                'id': int(row['id']),
                'name': row.get('name', '未命名房源') if not pd.isna(row.get('name')) else '未命名房源',
                'price': float(row['price']),
                'district': row.get('neighbourhood_group_cleansed', '未知区域'),
                'room_type': row.get('room_type', '未知房型'),
                'rating': float(row.get('review_scores_rating', 0)),
                'reviews_count': int(row.get('number_of_reviews', 0)),
                'picture_url': picture_url,
                'accommodates': int(row.get('accommodates', 0)),
                'bedrooms': int(row.get('bedrooms', 0)),
            })

        return results

    def get_available_districts(self):
        """获取所有可用区域列表"""
        if self.listings_df.empty:
            return []
        return sorted(self.listings_df['neighbourhood_group_cleansed'].dropna().unique().tolist())

    def get_available_room_types(self):
        """获取所有可用房型列表"""
        if self.listings_df.empty:
            return []
        return sorted(self.listings_df['room_type'].dropna().unique().tolist())

    def get_price_range(self):
        """获取价格范围"""
        if self.listings_df.empty:
            return 0, 500
        return int(self.listings_df['price'].min()), int(self.listings_df['price'].max())


# ===================== 全局实例（延迟加载） =====================
_engine_instance = None


def get_engine():
    """获取全局推荐引擎实例（单例模式）"""
    global _engine_instance
    if _engine_instance is None:
        _engine_instance = RecommendationEngine()
    return _engine_instance


# ===================== 测试代码 =====================
if __name__ == '__main__':
    engine = get_engine()

    # 测试推荐
    preferences = {
        'district': 'Eixample',
        'price_min': 50,
        'price_max': 150,
        'room_type': 'Entire home/apt',
        'accommodates': 2,
        'bedrooms': 1
    }

    print("\n===== 基于内容的推荐 =====")
    results = engine.recommend_by_content(preferences, top_n=5)
    for r in results:
        print(f"  {r['name'][:40]} | ${r['price']}/晚 | 评分: {r['rating']:.1f} | 相似度: {r['similarity_score']:.3f}")

    print("\n===== 协同过滤推荐 =====")
    results = engine.recommend_by_collaborative(preferences, top_n=5)
    for r in results:
        print(f"  {r['name'][:40]} | ${r['price']}/晚 | 评分: {r['rating']:.1f}")

    print("\n===== 混合推荐 =====")
    results = engine.recommend_hybrid(preferences, top_n=5)
    for r in results:
        print(f"  {r['name'][:40]} | ${r['price']}/晚 | 类型: {r['recommend_type']}")
