---
title: Web系统开发
tags:
  - Flask
  - Web开发
  - MVC
  - RESTful API
  - 数据库
  - 模块五
parent: "[[首页]]"
---

# Web系统开发

> [!info] 模块概述
> 本模块涵盖 PBL 项目三中 Web 系统的完整开发流程，包括 MVC 架构设计、Flask 后端开发、RESTful API 设计、前端交互技术，以及数据库设计。

---

## 5.1 MVC 架构

> [!tip] 核心架构
> MVC（Model-View-Controller）是 Web 开发的经典架构模式，将系统分为三层，实现关注点分离。

| 层级 | 技术 | 职责 | 示例 |
|:-----|:-----|:-----|:-----|
| 表现层（View） | HTML + Tailwind CSS | 用户界面展示 | 房源卡片、搜索框 |
| 控制层（Controller） | Flask 路由 | 请求处理与分发 | `@app.route('/api/listings')` |
| 服务层（Service） | Python 函数 | 业务逻辑处理 | 智能定价、推荐算法 |
| 数据层（Model） | SQLite + CSV | 数据持久化存储 | `SELECT * FROM listings` |

### MVC 数据流

```mermaid
flowchart LR
    U["用户浏览器"] -->|"HTTP 请求"| C["Controller<br/>Flask 路由"]
    C -->|"调用"| S["Service<br/>业务逻辑"]
    S -->|"查询"| M["Model<br/>SQLite 数据库"]
    M -->|"返回数据"| S
    S -->|"处理结果"| C
    C -->|"渲染模板"| V["View<br/>HTML + Tailwind"]
    V -->|"HTTP 响应"| U
```

> [!note] 为什么需要 MVC？
> - **解耦**：修改前端不影响后端逻辑，反之亦然
> - **可维护**：每层职责明确，便于团队协作
> - **可测试**：可以单独测试每一层的逻辑

---

## 5.2 Flask 核心知识点

> [!important] Flask 是 Python 最流行的轻量级 Web 框架

### 路由定义

```python
from flask import Flask, jsonify, request, render_template

app = Flask(__name__)

# 基本路由
@app.route('/')
def index():
    return render_template('index.html')

# 带参数的路由
@app.route('/listing/<int:listing_id>')
def get_listing(listing_id):
    listing = get_listing_from_db(listing_id)
    return render_template('listing.html', listing=listing)

# API 路由（返回 JSON）
@app.route('/api/listings', methods=['GET'])
def api_listings():
    listings = get_all_listings()
    return jsonify({'listings': listings})
```

### 请求处理

```python
# GET 请求参数
@app.route('/api/search')
def search():
    keyword = request.args.get('keyword', '')
    min_price = request.args.get('min_price', 0, type=float)
    max_price = request.args.get('max_price', float('inf'), type=float)
    results = search_listings(keyword, min_price, max_price)
    return jsonify({'results': results})

# POST 请求（JSON body）
@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')
    # 验证逻辑...
    return jsonify({'token': token, 'user': user_info})
```

### 数据库操作

```python
import sqlite3
from contextlib import closing

def get_db():
    """获取数据库连接"""
    conn = sqlite3.connect('app.db')
    conn.row_factory = sqlite3.Row  # 返回字典格式
    return conn

# 查询示例
def get_all_listings():
    with closing(get_db()) as db:
        cursor = db.execute('SELECT * FROM listings ORDER BY created_at DESC')
        return [dict(row) for row in cursor.fetchall()]

# 插入示例（参数化查询，防止 SQL 注入）
def create_user(email, password_hash, salt, role='user'):
    with closing(get_db()) as db:
        db.execute(
            'INSERT INTO users (email, password_hash, salt, role) VALUES (?, ?, ?, ?)',
            (email, password_hash, salt, role)
        )
        db.commit()
```

> [!warning] 安全提醒
> - 始终使用==参数化查询==（`?` 占位符），禁止字符串拼接 SQL
> - 详见 [[安全防护体系]]

---

## 5.3 RESTful API 设计原则

> [!abstract] REST（Representational State Transfer）
> REST 是一种 API 设计风格，通过 HTTP 方法（GET/POST/PUT/DELETE）对资源进行 CRUD 操作。

### HTTP 方法与操作对应

| HTTP 方法 | 操作 | 幂等性 | 示例 |
|:----------|:-----|:------|:-----|
| `GET` | 查询资源 | 是 | `GET /api/listings` 获取所有房源 |
| `POST` | 创建资源 | 否 | `POST /api/listings` 创建新房源 |
| `PUT` | 更新资源 | 是 | `PUT /api/listings/1` 更新房源 1 |
| `DELETE` | 删除资源 | 是 | `DELETE /api/listings/1` 删除房源 1 |

### 常用状态码

| 状态码 | 含义 | 使用场景 |
|:-------|:-----|:---------|
| 200 | OK | 请求成功 |
| 201 | Created | 资源创建成功 |
| 400 | Bad Request | 请求参数错误 |
| 401 | Unauthorized | 未认证 |
| 403 | Forbidden | 无权限 |
| 404 | Not Found | 资源不存在 |
| 500 | Internal Server Error | 服务器内部错误 |

### API 设计示例

```python
# ========== 房源 API ==========

# 获取房源列表
@app.route('/api/listings', methods=['GET'])
def get_listings():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    listings = query_listings(page, per_page)
    return jsonify({
        'code': 200,
        'data': listings,
        'total': count_listings()
    })

# 获取单个房源
@app.route('/api/listings/<int:listing_id>', methods=['GET'])
def get_listing(listing_id):
    listing = query_listing(listing_id)
    if not listing:
        return jsonify({'code': 404, 'message': '房源不存在'}), 404
    return jsonify({'code': 200, 'data': listing})

# 创建房源
@app.route('/api/listings', methods=['POST'])
@require_login
def create_listing():
    data = request.get_json()
    listing_id = insert_listing(data)
    return jsonify({'code': 201, 'data': {'id': listing_id}}), 201

# 更新房源
@app.route('/api/listings/<int:listing_id>', methods=['PUT'])
@require_login
def update_listing(listing_id):
    data = request.get_json()
    update_listing_db(listing_id, data)
    return jsonify({'code': 200, 'message': '更新成功'})

# 删除房源
@app.route('/api/listings/<int:listing_id>', methods=['DELETE'])
@require_admin
def delete_listing(listing_id):
    delete_listing_db(listing_id)
    return jsonify({'code': 200, 'message': '删除成功'})
```

---

## 5.4 前端核心技术

> [!note] 前端技术栈
> 本项目前端使用原生 HTML + Tailwind CSS + JavaScript（Fetch API），无需框架。

### Tailwind CSS

```html
<!-- 房源卡片示例 -->
<div class="bg-white rounded-lg shadow-md overflow-hidden hover:shadow-xl transition-shadow">
    <img src="{{ listing.image }}" class="w-full h-48 object-cover" alt="房源图片">
    <div class="p-4">
        <h3 class="text-lg font-bold text-gray-800">{{ listing.title }}</h3>
        <p class="text-gray-600 mt-1">{{ listing.location }}</p>
        <div class="flex justify-between items-center mt-3">
            <span class="text-xl font-bold text-blue-600">${{ listing.price }}/晚</span>
            <span class="text-sm text-gray-500">
                <i class="fas fa-star text-yellow-400"></i> {{ listing.rating }}
            </span>
        </div>
    </div>
</div>
```

### Fetch API

```javascript
// GET 请求 - 获取房源列表
async function fetchListings(page = 1) {
    try {
        const response = await fetch(`/api/listings?page=${page}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        renderListings(data.data);
    } catch (error) {
        console.error('获取房源失败:', error);
        showToast('加载失败，请重试', 'error');
    }
}

// POST 请求 - 提交表单
async function submitForm(formData) {
    const token = localStorage.getItem('token');
    const response = await fetch('/api/listings', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify(formData)
    });
    return await response.json();
}
```

### localStorage

```javascript
// 存储用户 token
localStorage.setItem('token', response.token);
localStorage.setItem('user', JSON.stringify(response.user));

// 读取
const token = localStorage.getItem('token');
const user = JSON.parse(localStorage.getItem('user'));

// 删除（登出）
localStorage.removeItem('token');
localStorage.removeItem('user');
```

### DOM 操作

```javascript
// 动态渲染房源列表
function renderListings(listings) {
    const container = document.getElementById('listings-container');
    container.innerHTML = listings.map(listing => `
        <div class="listing-card" data-id="${listing.id}">
            <h3>${listing.title}</h3>
            <p>${listing.price}/晚</p>
        </div>
    `).join('');
}

// 事件委托
document.getElementById('listings-container').addEventListener('click', (e) => {
    const card = e.target.closest('.listing-card');
    if (card) {
        const id = card.dataset.id;
        window.location.href = `/listing/${id}`;
    }
});
```

---

## 5.5 数据库设计（5 张表）

> [!important] 核心数据表
> 本项目使用 SQLite 数据库，设计 5 张核心表覆盖用户、房源、投诉、消息、支付、评价功能。

| 表名 | 用途 | 关键字段 |
|:-----|:-----|:---------|
| `users` | 用户信息 | id, email, password_hash, role, salt |
| `complaints` | 投诉 | id, user_id, content, status, created_at |
| `messages` | 消息 | id, sender_id, receiver_id, content |
| `payments` | 支付 | id, user_id, listing_id, amount, status |
| `reviews` | 评价 | id, user_id, listing_id, rating, comment |

### 表结构详情

```sql
-- 用户表
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    role TEXT DEFAULT 'user',       -- user / admin
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 投诉表
CREATE TABLE complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    status TEXT DEFAULT 'pending',  -- pending / resolved
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- 消息表
CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id INTEGER NOT NULL,
    receiver_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (sender_id) REFERENCES users(id),
    FOREIGN KEY (receiver_id) REFERENCES users(id)
);

-- 支付表
CREATE TABLE payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    listing_id INTEGER NOT NULL,
    amount REAL NOT NULL,
    status TEXT DEFAULT 'pending',  -- pending / completed / failed
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (listing_id) REFERENCES listings(id)
);

-- 评价表
CREATE TABLE reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    listing_id INTEGER NOT NULL,
    rating INTEGER CHECK(rating BETWEEN 1 AND 5),
    comment TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (listing_id) REFERENCES listings(id)
);
```

> [!tip] 设计要点
> - 所有表使用 `id` 作为主键（自增整数）
> - 外键约束保证数据一致性
> - `status` 字段使用枚举值（TEXT 类型），便于状态管理
> - `created_at` 记录创建时间，默认当前时间戳

---

## 5.6 Flask 蓝图（Blueprint）与项目组织

> [!note] 为什么使用蓝图？
> 当项目规模增大时，将所有路由写在同一个文件中会导致代码难以维护。Flask Blueprint 提供了一种模块化的方式来组织路由。

### 项目目录结构

```
project/
├── app.py                 # 应用入口
├── config.py              # 配置文件
├── models/
│   ├── __init__.py
│   ├── user.py            # 用户模型
│   └── listing.py         # 房源模型
├── routes/
│   ├── __init__.py
│   ├── auth.py            # 认证蓝图
│   ├── listings.py        # 房源蓝图
│   └── api.py             # API 蓝图
├── services/
│   ├── __init__.py
│   ├── auth_service.py    # 认证业务逻辑
│   └── listing_service.py # 房源业务逻辑
├── templates/             # HTML 模板
├── static/                # 静态资源
└── app.db                 # SQLite 数据库
```

### 蓝图定义与注册

```python
# routes/auth.py
from flask import Blueprint

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

@auth_bp.route('/login', methods=['POST'])
def login():
    # 登录逻辑
    pass

@auth_bp.route('/register', methods=['POST'])
def register():
    # 注册逻辑
    pass

# routes/listings.py
from flask import Blueprint

listing_bp = Blueprint('listings', __name__, url_prefix='/listings')

@listing_bp.route('/', methods=['GET'])
def get_listings():
    # 获取房源列表
    pass

# app.py - 注册蓝图
from flask import Flask
from routes.auth import auth_bp
from routes.listings import listing_bp

app = Flask(__name__)
app.register_blueprint(auth_bp)
app.register_blueprint(listing_bp)
```

> [!tip] 蓝图的优势
> - **模块化**：每个功能模块独立文件，职责清晰
> - **URL 前缀**：通过 `url_prefix` 自动添加前缀，避免路由冲突
> - **可复用**：蓝图可以在不同项目中复用

---

## 5.7 前后端交互流程

> [!important] 完整交互示例
> 以下展示用户登录的完整前后端交互流程，涵盖 Fetch API 请求、Token 存储、页面跳转。

### 交互流程图

```mermaid
sequenceDiagram
    participant U as 用户浏览器
    participant F as Flask 后端
    participant D as SQLite 数据库

    U->>F: POST /api/login {email, password}
    F->>D: SELECT * FROM users WHERE email=?
    D-->>F: 用户记录（含 password_hash, salt）
    F->>F: PBKDF2 验证密码
    F->>F: 生成 HMAC Token
    F-->>U: {code: 200, token: "xxx", user: {...}}
    U->>U: localStorage.setItem('token', token)
    U->>F: GET /api/listings (Header: Authorization: Bearer xxx)
    F->>F: 验证 Token 签名
    F->>D: SELECT * FROM listings
    D-->>F: 房源数据
    F-->>U: {code: 200, data: [...]}
    U->>U: 渲染房源列表
```

### 前端完整代码

```javascript
// ========== 登录功能 ==========
async function handleLogin(event) {
    event.preventDefault();

    const email = document.getElementById('email').value;
    const password = document.getElementById('password').value;

    try {
        const response = await fetch('/api/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password })
        });

        const result = await response.json();

        if (result.code === 200) {
            // 存储 Token 和用户信息
            localStorage.setItem('token', result.data.token);
            localStorage.setItem('user', JSON.stringify(result.data.user));

            // 显示成功提示
            showToast('登录成功！', 'success');

            // 跳转到首页
            setTimeout(() => {
                window.location.href = '/';
            }, 1000);
        } else {
            showToast(result.message || '登录失败', 'error');
        }
    } catch (error) {
        showToast('网络错误，请重试', 'error');
    }
}

// ========== 带认证的请求封装 ==========
async function authFetch(url, options = {}) {
    const token = localStorage.getItem('token');

    const headers = {
        'Content-Type': 'application/json',
        ...options.headers
    };

    if (token) {
        headers['Authorization'] = `Bearer ${token}`;
    }

    const response = await fetch(url, { ...options, headers });

    // Token 过期处理
    if (response.status === 401) {
        localStorage.removeItem('token');
        localStorage.removeItem('user');
        window.location.href = '/login';
        throw new Error('Token 已过期');
    }

    return response;
}

// ========== 获取房源列表（需登录） ==========
async function loadMyListings() {
    const response = await authFetch('/api/my-listings');
    const result = await response.json();

    if (result.code === 200) {
        renderListings(result.data);
    }
}
```

### 后端 Token 验证装饰器

```python
from functools import wraps
import hmac
import hashlib
import json

SECRET_KEY = 'your-secret-key'

def verify_token(f):
    """Token 验证装饰器"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        if not token:
            return jsonify({'code': 401, 'message': '未提供 Token'}), 401

        try:
            # 分离 payload 和签名
            payload, signature = token.rsplit('.', 1)
            expected_sig = hmac.new(
                SECRET_KEY.encode(),
                payload.encode(),
                hashlib.sha256
            ).hexdigest()

            if not hmac.compare_digest(signature, expected_sig):
                return jsonify({'code': 401, 'message': 'Token 无效'}), 401

            # 解析 payload
            user_data = json.loads(payload)
            request.user = user_data
        except Exception:
            return jsonify({'code': 401, 'message': 'Token 解析失败'}), 401

        return f(*args, **kwargs)
    return decorated_function

# 使用装饰器
@app.route('/api/my-listings')
@verify_token
def my_listings():
    user_id = request.user['id']
    listings = get_listings_by_user(user_id)
    return jsonify({'code': 200, 'data': listings})
```

---

## 5.8 数据库 SQL 语句速查

> [!note] 常用 SQL 操作

### 增删改查（CRUD）

```sql
-- ========== CREATE（增） ==========
INSERT INTO users (email, password_hash, salt, role)
VALUES (?, ?, ?, ?);

INSERT INTO reviews (user_id, listing_id, rating, comment)
VALUES (?, ?, ?, ?);

-- ========== READ（查） ==========
-- 查询所有
SELECT * FROM listings;

-- 条件查询
SELECT * FROM listings WHERE price BETWEEN ? AND ?;

-- 模糊搜索
SELECT * FROM listings WHERE title LIKE ?;  -- '%keyword%'

-- 排序与分页
SELECT * FROM listings
ORDER BY created_at DESC
LIMIT ? OFFSET ?;

-- 聚合查询
SELECT COUNT(*) as total, AVG(rating) as avg_rating
FROM reviews
WHERE listing_id = ?;

-- 多表联查
SELECT l.*, u.email as host_email
FROM listings l
JOIN users u ON l.host_id = u.id
WHERE l.id = ?;

-- ========== UPDATE（改） ==========
UPDATE listings
SET title = ?, price = ?, description = ?
WHERE id = ?;

UPDATE complaints
SET status = 'resolved'
WHERE id = ?;

-- ========== DELETE（删） ==========
DELETE FROM listings WHERE id = ?;
DELETE FROM messages WHERE id = ? AND sender_id = ?;
```

### 高级查询

```sql
-- 子查询：获取有评价的房源
SELECT * FROM listings
WHERE id IN (SELECT DISTINCT listing_id FROM reviews);

-- 分组统计：每个房源的评价数和平均评分
SELECT listing_id,
       COUNT(*) as review_count,
       ROUND(AVG(rating), 1) as avg_rating
FROM reviews
GROUP BY listing_id
HAVING COUNT(*) >= 3
ORDER BY avg_rating DESC;

-- CASE WHEN 条件表达式
SELECT *,
    CASE
        WHEN status = 'pending' THEN '待处理'
        WHEN status = 'resolved' THEN '已解决'
        ELSE '未知'
    END as status_text
FROM complaints;
```

---

## 5.9 Tailwind CSS 常用类速查

> [!tip] Tailwind CSS 是一个实用优先（Utility-First）的 CSS 框架

### 布局

| 类名 | 作用 | 示例 |
|:-----|:-----|:-----|
| `flex` | 弹性布局 | `class="flex items-center justify-between"` |
| `grid` | 网格布局 | `class="grid grid-cols-3 gap-4"` |
| `container` | 居中容器 | `class="container mx-auto px-4"` |
| `hidden` | 隐藏元素 | `class="hidden md:block"` |

### 间距

| 类名 | 作用 |
|:-----|:-----|
| `p-4` | 内边距 1rem（16px） |
| `px-6` | 左右内边距 1.5rem |
| `py-2` | 上下内边距 0.5rem |
| `m-auto` | 外边距自动（居中） |
| `space-y-4` | 子元素垂直间距 1rem |

### 颜色与文字

| 类名 | 作用 |
|:-----|:-----|
| `text-blue-600` | 蓝色文字 |
| `text-2xl font-bold` | 大号粗体 |
| `bg-white rounded-lg shadow-md` | 白色圆角阴影卡片 |
| `bg-gray-100 hover:bg-gray-200` | 灰色背景，悬停变深 |

### 响应式

```html
<!-- 移动端单列，平板双列，桌面三列 -->
<div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
    <!-- 房源卡片 -->
</div>

<!-- 移动端隐藏，桌面显示 -->
<div class="hidden lg:block">
    <p>仅在桌面端显示</p>
</div>
```

### 常用组件样式

```html
<!-- 按钮 -->
<button class="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg transition-colors">
    提交
</button>

<!-- 输入框 -->
<input type="text"
    class="w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
    placeholder="请输入...">

<!-- 提示消息 -->
<div class="bg-green-100 text-green-700 px-4 py-3 rounded-lg">
    操作成功！
</div>

<!-- 导航栏 -->
<nav class="bg-white shadow-md px-6 py-4 flex items-center justify-between">
    <a href="/" class="text-xl font-bold text-blue-600">Logo</a>
    <div class="flex space-x-4">
        <a href="/listings" class="text-gray-600 hover:text-blue-600">房源</a>
        <a href="/login" class="bg-blue-600 text-white px-4 py-2 rounded-lg">登录</a>
    </div>
</nav>
```

---

> [!quote] 相关笔记
> - [[首页]] | [[机器学习模型详解]] | [[安全防护体系]]
