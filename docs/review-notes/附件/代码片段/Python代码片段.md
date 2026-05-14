---
title: Python代码片段
tags:
  - Python
  - 代码
  - 速查
---

# Python 代码片段

> [!summary] 概述
> 本文档按模块整理 PBL 项目三中的关键 Python 代码片段，涵盖数据清洗、EDA 可视化、特征工程、模型训练、Flask 路由、密码哈希、Token 签名及 PyInstaller 路径处理。

---

## 一、数据清洗代码

### 1.1 缺失值处理

```python
import pandas as pd
import numpy as np

# 读取数据
df = pd.read_csv('data.csv')

# 查看缺失值
print(df.isnull().sum())
print(f"缺失比例:\n{df.isnull().mean() * 100}%")

# 删除缺失值（缺失比例 < 5% 的列）
threshold = 0.05
cols_to_drop = df.columns[df.isnull().mean() > threshold]
df = df.drop(columns=cols_to_drop)

# 数值型：中位数填充（推荐，对异常值鲁棒）
num_cols = df.select_dtypes(include=[np.number]).columns
df[num_cols] = df[num_cols].fillna(df[num_cols].median())

# 分类型：众数填充
cat_cols = df.select_dtypes(include=['object']).columns
for col in cat_cols:
    df[col] = df[col].fillna(df[col].mode()[0])
```

### 1.2 异常值处理

```python
# IQR 方法识别异常值
def detect_outliers_iqr(df, column):
    Q1 = df[column].quantile(0.25)
    Q3 = df[column].quantile(0.75)
    IQR = Q3 - Q1
    lower_bound = Q1 - 1.5 * IQR
    upper_bound = Q3 + 1.5 * IQR
    outliers = df[(df[column] < lower_bound) | (df[column] > upper_bound)]
    return outliers, lower_bound, upper_bound

# 处理异常值：用边界值截断（Winsorization）
def winsorize(df, column):
    Q1 = df[column].quantile(0.25)
    Q3 = df[column].quantile(0.75)
    IQR = Q3 - Q1
    lower = Q1 - 1.5 * IQR
    upper = Q3 + 1.5 * IQR
    df[column] = df[column].clip(lower, upper)
    return df
```

### 1.3 重复值处理

```python
# 检测重复值
print(f"重复行数: {df.duplicated().sum()}")

# 删除重复值
df = df.drop_duplicates()

# 基于特定列去重
df = df.drop_duplicates(subset=['id', 'name'], keep='first')
```

### 1.4 数据类型转换

```python
# 日期转换
df['date'] = pd.to_datetime(df['date'], format='%Y-%m-%d')

# 数值转换
df['price'] = pd.to_numeric(df['price'], errors='coerce')

# 分类转换
df['category'] = df['category'].astype('category')
```

---

## 二、EDA 可视化代码

### 2.1 基础统计可视化

```python
import matplotlib.pyplot as plt
import seaborn as sns

# 设置中文字体
plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False

# 分布图（直方图 + KDE）
fig, axes = plt.subplots(1, 2, figsize=(14, 5))

# 直方图
axes[0].hist(df['price'], bins=30, color='steelblue', edgecolor='white')
axes[0].set_title('价格分布直方图')
axes[0].set_xlabel('价格')
axes[0].set_ylabel('频数')

# 箱线图
axes[1].boxplot(df['price'], vert=True)
axes[1].set_title('价格箱线图')

plt.tight_layout()
plt.savefig('output/distribution.png', dpi=150)
plt.show()
```

### 2.2 相关性热力图

```python
# 计算相关系数矩阵
corr_matrix = df.select_dtypes(include=[np.number]).corr()

# 绘制热力图
plt.figure(figsize=(12, 10))
sns.heatmap(
    corr_matrix,
    annot=True,          # 显示数值
    fmt='.2f',           # 保留两位小数
    cmap='RdBu_r',       # 红蓝色调
    center=0,            # 以 0 为中心
    square=True,         # 正方形格子
    linewidths=0.5
)
plt.title('特征相关性热力图')
plt.tight_layout()
plt.savefig('output/correlation_heatmap.png', dpi=150)
plt.show()
```

### 2.3 散点图（特征关系）

```python
# 散点图 + 回归线
plt.figure(figsize=(10, 6))
sns.regplot(
    data=df,
    x='area',
    y='price',
    scatter_kws={'alpha': 0.5, 's': 30},
    line_kws={'color': 'red'}
)
plt.title('面积 vs 价格')
plt.xlabel('面积 (m²)')
plt.ylabel('价格 (万元)')
plt.savefig('output/scatter_area_price.png', dpi=150)
plt.show()
```

---

## 三、特征工程代码

### 3.1 标准化

```python
from sklearn.preprocessing import StandardScaler

scaler = StandardScaler()
numeric_features = ['area', 'rooms', 'age']

# 拟合并转换
df[numeric_features] = scaler.fit_transform(df[numeric_features])

# 查看标准化后的统计量
print(df[numeric_features].describe())
# 均值 ≈ 0, 标准差 ≈ 1
```

### 3.2 归一化

```python
from sklearn.preprocessing import MinMaxScaler

scaler = MinMaxScaler()
df[numeric_features] = scaler.fit_transform(df[numeric_features])
# 所有值在 [0, 1] 范围内
```

### 3.3 TF-IDF 文本特征

```python
from sklearn.feature_extraction.text import TfidfVectorizer

# 创建 TF-IDF 向量化器
tfidf = TfidfVectorizer(
    max_features=1000,    # 最多保留 1000 个特征词
    stop_words='english', # 去除停用词
    ngram_range=(1, 2)    # 1-gram 和 2-gram
)

# 拟合并转换文本数据
tfidf_matrix = tfidf.fit_transform(df['description'])

# 查看特征词列表
feature_names = tfidf.get_feature_names_out()
print(f"特征数量: {len(feature_names)}")
```

### 3.4 类别编码

```python
from sklearn.preprocessing import LabelEncoder

# 标签编码（有序类别）
le = LabelEncoder()
df['category_encoded'] = le.fit_transform(df['category'])

# 独热编码（无序类别）
df = pd.get_dummies(df, columns=['city'], prefix='city')
```

---

## 四、模型训练代码

### 4.1 数据集划分

```python
from sklearn.model_selection import train_test_split

X = df.drop('target', axis=1)
y = df['target']

# 80% 训练集, 20% 测试集
X_train, X_test, y_train, y_test = train_test_split(
    X, y,
    test_size=0.2,
    random_state=42,
    stratify=y  # 分层抽样（分类任务）
)
```

### 4.2 GBDT 模型

```python
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import r2_score, mean_squared_error, mean_absolute_error

# 创建 GBDT 模型
model = GradientBoostingRegressor(
    n_estimators=200,      # 树的数量
    learning_rate=0.1,     # 学习率
    max_depth=5,           # 树的最大深度
    min_samples_split=10,  # 分裂所需最小样本数
    subsample=0.8,         # 样本采样比例
    random_state=42
)

# 训练
model.fit(X_train, y_train)

# 预测
y_pred = model.predict(X_test)

# 评估
r2 = r2_score(y_test, y_pred)
rmse = np.sqrt(mean_squared_error(y_test, y_pred))
mae = mean_absolute_error(y_test, y_pred)

print(f"R²:   {r2:.4f}")
print(f"RMSE: {rmse:.4f}")
print(f"MAE:  {mae:.4f}")
```

### 4.3 随机森林模型

```python
from sklearn.ensemble import RandomForestRegressor

model = RandomForestRegressor(
    n_estimators=200,
    max_depth=10,
    min_samples_split=5,
    random_state=42,
    n_jobs=-1  # 使用全部 CPU 核心
)

model.fit(X_train, y_train)
y_pred = model.predict(X_test)
```

### 4.4 特征重要性

```python
# 获取特征重要性
importance = model.feature_importances_
feature_importance = pd.DataFrame({
    'feature': X.columns,
    'importance': importance
}).sort_values('importance', ascending=False)

# 可视化
plt.figure(figsize=(10, 6))
sns.barplot(data=feature_importance.head(15), x='importance', y='feature')
plt.title('Top 15 特征重要性')
plt.tight_layout()
plt.savefig('output/feature_importance.png', dpi=150)
plt.show()
```

---

## 五、Flask 路由代码

### 5.1 基本路由

```python
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

@app.route('/')
def index():
    """首页"""
    return render_template('index.html')

@app.route('/about')
def about():
    """关于页面"""
    return render_template('about.html')
```

### 5.2 API 路由

```python
@app.route('/api/data', methods=['GET'])
def get_data():
    """获取数据 API"""
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 10, type=int)
    keyword = request.args.get('keyword', '')

    # 查询数据
    query = Data.query
    if keyword:
        query = query.filter(Data.name.contains(keyword))

    pagination = query.paginate(page=page, per_page=per_page)

    return jsonify({
        'results': [item.to_dict() for item in pagination.items],
        'total': pagination.total,
        'pages': pagination.pages,
        'current_page': page
    })

@app.route('/api/predict', methods=['POST'])
def predict():
    """AI 预测 API"""
    data = request.get_json()
    features = data.get('features', [])

    # 模型预测
    prediction = model.predict([features])

    return jsonify({
        'prediction': prediction[0],
        'status': 'success'
    })
```

### 5.3 用户认证路由

```python
from functools import wraps

def login_required(f):
    """登录验证装饰器"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        if not token:
            return jsonify({'error': '未登录'}), 401

        try:
            payload = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
            # 将用户信息存入请求上下文
            request.user_id = payload['user_id']
        except jwt.ExpiredSignatureError:
            return jsonify({'error': 'Token 已过期'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'error': '无效 Token'}), 401

        return f(*args, **kwargs)
    return decorated

@app.route('/api/profile', methods=['GET'])
@login_required
def get_profile():
    """获取用户信息（需登录）"""
    user = User.query.get(request.user_id)
    return jsonify(user.to_dict())
```

---

## 六、密码哈希代码

### 6.1 PBKDF2 密码哈希

```python
import hashlib
import os
import base64

def hash_password(password: str) -> str:
    """生成密码哈希（注册时使用）"""
    # 生成随机盐值（32 字节）
    salt = os.urandom(32)

    # 使用 PBKDF2 派生密钥
    key = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode('utf-8'),
        salt,
        100000  # 迭代次数
    )

    # 拼接盐值和密钥，Base64 编码存储
    stored = base64.b64encode(salt + key).decode('utf-8')
    return stored

def verify_password(password: str, stored_hash: str) -> bool:
    """验证密码（登录时使用）"""
    # 解码存储的哈希
    decoded = base64.b64decode(stored_hash.encode('utf-8'))

    # 提取盐值（前 32 字节）和原始密钥
    salt = decoded[:32]
    original_key = decoded[32:]

    # 用相同盐值重新计算
    new_key = hashlib.pbkdf2_hmac(
        'sha256',
        password.encode('utf-8'),
        salt,
        100000
    )

    # 比较密钥（使用 hmac.compare_digest 防止时序攻击）
    return hmac.compare_digest(new_key, original_key)

import hmac

# 使用示例
stored = hash_password('MyPassword123')  # 注册
is_valid = verify_password('MyPassword123', stored)  # 登录验证
```

---

## 七、Token 签名代码

### 7.1 JWT Token 生成与验证

```python
import jwt
import datetime

SECRET_KEY = 'your-secret-key-here'  # 实际项目从配置读取

def generate_token(user_id: int, username: str) -> str:
    """生成 JWT Token"""
    payload = {
        'user_id': user_id,
        'username': username,
        'iat': datetime.datetime.utcnow(),          # 签发时间
        'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=24)  # 过期时间
    }

    token = jwt.encode(
        payload,
        SECRET_KEY,
        algorithm='HS256'
    )

    return token

def verify_token(token: str) -> dict:
    """验证 JWT Token"""
    try:
        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=['HS256']
        )
        return {'valid': True, 'payload': payload}
    except jwt.ExpiredSignatureError:
        return {'valid': False, 'error': 'Token 已过期'}
    except jwt.InvalidTokenError:
        return {'valid': False, 'error': '无效 Token'}

# 使用示例
token = generate_token(user_id=1, username='admin')
result = verify_token(token)
```

### 7.2 Token 刷新机制

```python
def refresh_token(old_token: str) -> str:
    """刷新 Token"""
    result = verify_token(old_token)

    if not result['valid']:
        if result['error'] == 'Token 已过期':
            # Token 过期但格式正确，可以刷新
            # 实际项目中应使用 refresh_token 机制
            raise ValueError('请重新登录')
        raise ValueError('无效 Token')

    payload = result['payload']
    # 生成新 Token
    return generate_token(payload['user_id'], payload['username'])
```

---

## 八、PyInstaller 路径处理代码

### 8.1 基础资源路径处理

```python
import sys
import os

def resource_path(relative_path):
    """
    获取资源文件的绝对路径
    兼容开发环境和 PyInstaller 打包环境
    """
    if hasattr(sys, '_MEIPASS'):
        # PyInstaller --onefile 模式：临时解压目录
        base_path = sys._MEIPASS
    else:
        # 开发环境：当前工作目录
        base_path = os.path.abspath('.')

    return os.path.join(base_path, relative_path)

# 使用示例
config_path = resource_path('config.json')
template_dir = resource_path('templates')
static_dir = resource_path('static')
```

### 8.2 Flask 应用路径配置

```python
from flask import Flask

def create_app():
    app = Flask(
        __name__,
        template_folder=resource_path('templates'),
        static_folder=resource_path('static')
    )

    # 加载配置文件
    config_path = resource_path('config.json')
    with open(config_path, 'r', encoding='utf-8') as f:
        app.config.update(json.load(f))

    return app
```

### 8.3 PyInstaller spec 文件示例

```python
# myapp.spec
# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('templates', 'templates'),
        ('static', 'static'),
        ('config.json', '.'),
    ],
    hiddenimports=[
        'myapp.utils',
        'myapp.models',
    ],
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MyApp',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # 隐藏控制台
    icon='app.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='MyApp',
)
```

---

## 相关链接

- [[首页]]
- [[核心公式速查]]
- [[高频考点速记]]
- [[知识卡片合集]]
