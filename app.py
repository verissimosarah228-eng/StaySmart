"""
Airbnb 智能推荐与定价系统 - Flask 后端
加载真实 CSV 数据，提供 API 接口
"""
import os
import sys
import io
import json
import uuid
import random
import ast
import hashlib
import sqlite3
import logging
import pandas as pd
import numpy as np
from datetime import datetime
from flask import Flask, Response, jsonify, request, send_from_directory, g
try:
    from flask_cors import CORS
    _HAS_CORS = True
except ImportError:
    _HAS_CORS = False

logger = logging.getLogger(__name__)

# 安全：Token HMAC 签名密钥
TOKEN_SECRET = os.environ.get('TOKEN_SECRET', os.urandom(32).hex())

def sign_token(payload_b64):
    """对 base64 token payload 添加 HMAC-SHA256 签名"""
    import hmac as _hmac
    sig = _hmac.new(TOKEN_SECRET.encode(), payload_b64.encode(), hashlib.sha256).hexdigest()[:16]
    return payload_b64 + '.' + sig

def verify_token(token_str):
    """验证 token 签名并返回 (payload, user_id, role, ts) 或 None"""
    import hmac as _hmac, base64, time
    parts = token_str.split('.')
    if len(parts) != 2:
        return None
    payload_b64, sig = parts
    expected_sig = _hmac.new(TOKEN_SECRET.encode(), payload_b64.encode(), hashlib.sha256).hexdigest()[:16]
    if not _hmac.compare_digest(sig, expected_sig):
        return None
    try:
        decoded = base64.b64decode(payload_b64).decode('utf-8')
        p = decoded.split(':')
        if len(p) != 3:
            return None
        return decoded, p[0], p[1], float(p[2])
    except Exception:
        return None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# PyInstaller path resolution: onefile uses sys._MEIPASS, onedir uses _internal/
EXE_DIR = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else BASE_DIR
if getattr(sys, 'frozen', False):
    # onefile: resources extracted to temp dir (sys._MEIPASS)
    # onedir: resources in _internal/ subdirectory
    _meipass = getattr(sys, '_MEIPASS', None)
    if _meipass and os.path.isdir(os.path.join(_meipass, 'static')):
        BASE_DIR = _meipass
    else:
        _internal = os.path.join(EXE_DIR, '_internal')
        BASE_DIR = _internal if os.path.isdir(os.path.join(_internal, 'static')) else EXE_DIR
DATA_DIR = os.path.join(BASE_DIR, 'data_deploy')
MODELS_DIR = os.path.join(BASE_DIR, 'models')
LISTINGS_PATH = os.path.join(DATA_DIR, 'listings.csv')
CALENDAR_SUMMARY_PATH = os.path.join(DATA_DIR, 'calendar_summary.csv')
CALENDAR_MONTHLY_PATH = os.path.join(DATA_DIR, 'calendar_monthly.csv')
REVIEWS_SUMMARY_PATH = os.path.join(DATA_DIR, 'reviews_summary.csv')
ANALYSIS_PATH = os.path.join(MODELS_DIR, 'analysis_results.json')
# Database must be in writable location (exe directory, not _internal)
DB_PATH = os.path.join(EXE_DIR, 'airbnb.db')

app = Flask(__name__, static_folder=os.path.join(BASE_DIR, 'static'), static_url_path='/static', template_folder=os.path.join(BASE_DIR, 'templates'))
# 安全修复：CORS 配置增强 (VULN-06)
ALLOWED_ORIGINS = os.environ.get('CORS_ORIGINS', 'http://localhost:5000,http://127.0.0.1:5000,https://zuiwen.pythonanywhere.com').split(',')
if _HAS_CORS:
    CORS(app, resources={r"/*": {
        "origins": ALLOWED_ORIGINS,
        "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        "allow_headers": ["Content-Type", "Authorization"],
        "supports_credentials": False
    }})
else:
    @app.after_request
    def _cors(resp):
        origin = request.headers.get('Origin', '')
        if origin in ALLOWED_ORIGINS:
            resp.headers['Access-Control-Allow-Origin'] = origin
        resp.headers['Access-Control-Allow-Methods'] = 'GET,POST,PUT,DELETE,OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = 'Content-Type,Authorization'
        return resp

# ========== 速率限制器 (VULN-09) ==========
import time

_rate_limit_store = {}  # {ip: {'count': int, 'window_start': float}}

def rate_limit(max_requests=60, window_seconds=60):
    """基于内存的简单速率限制装饰器，按 IP 限制请求频率"""
    def decorator(f):
        from functools import wraps
        @wraps(f)
        def wrapped(*args, **kwargs):
            # 清理过期条目
            now = time.time()
            expired = [k for k, v in _rate_limit_store.items() if now - v['window_start'] >= window_seconds]
            for k in expired:
                del _rate_limit_store[k]
            client_ip = request.remote_addr or '127.0.0.1'
            entry = _rate_limit_store.get(client_ip)
            if entry is None or (now - entry['window_start']) >= window_seconds:
                _rate_limit_store[client_ip] = {'count': 1, 'window_start': now}
            else:
                entry['count'] += 1
                if entry['count'] > max_requests:
                    return jsonify({'error': '请求过于频繁，请稍后再试'}), 429
            return f(*args, **kwargs)
        return wrapped
    return decorator

# ========== 安全响应头中间件 ==========

@app.after_request
def set_security_headers(response):
    """为所有响应添加安全相关的 HTTP 头"""
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=(), payment=()'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Content-Security-Policy'] = "default-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.tailwindcss.com https://fonts.googleapis.com https://fonts.gstatic.com data: blob:; script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.tailwindcss.com; script-src-elem 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.tailwindcss.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.tailwindcss.com https://fonts.gstatic.com; style-src-elem 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.tailwindcss.com https://fonts.gstatic.com; img-src 'self' data: blob: https:; connect-src 'self' https://cdn.tailwindcss.com https://fonts.googleapis.com https://fonts.gstatic.com https://images.unsplash.com https://a0.muscache.com; font-src 'self' https://fonts.gstatic.com data:; frame-ancestors 'self';"
    # Prevent caching of API responses
    if request.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate'
        response.headers['Pragma'] = 'no-cache'
    return response

# ========== SQLite 数据库 ==========
def get_db():
    """获取数据库连接（每个请求独立连接）"""
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH, timeout=10)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(exception):
    """请求结束后关闭数据库连接"""
    db = g.pop('db', None)
    if db is not None:
        db.close()

def init_db():
    """初始化数据库表结构"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=ON')
    c = conn.cursor()

    # 用户表
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT DEFAULT 'tourist',
        avatar TEXT DEFAULT 'U',
        created_at TEXT DEFAULT (datetime('now','localtime'))
    )''')

    # 房东认证申请表
    c.execute('''CREATE TABLE IF NOT EXISTS host_applications (
        id TEXT PRIMARY KEY,
        user_id TEXT UNIQUE NOT NULL,
        user_name TEXT DEFAULT '',
        id_card TEXT DEFAULT '',
        property_license TEXT DEFAULT '',
        property_address TEXT DEFAULT '',
        property_desc TEXT DEFAULT '',
        status TEXT DEFAULT 'pending',
        review_note TEXT DEFAULT '',
        reviewed_by TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now','localtime')),
        reviewed_at TEXT DEFAULT ''
    )''')

    # 房源上架表
    c.execute('''CREATE TABLE IF NOT EXISTS listings_published (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        user_name TEXT DEFAULT '',
        name TEXT DEFAULT '',
        price REAL DEFAULT 0,
        platform_price REAL DEFAULT 0,
        star_rating REAL DEFAULT 0,
        district TEXT DEFAULT '',
        room_type TEXT DEFAULT '',
        status TEXT DEFAULT 'active',
        created_at TEXT DEFAULT (datetime('now','localtime'))
    )''')

    # 投诉表
    c.execute('''CREATE TABLE IF NOT EXISTS complaints (
        id TEXT PRIMARY KEY,
        user_id TEXT,
        user_name TEXT DEFAULT '',
        type TEXT NOT NULL,
        listing_id TEXT DEFAULT '',
        listing_name TEXT DEFAULT '',
        description TEXT NOT NULL,
        contact TEXT DEFAULT '',
        status TEXT DEFAULT 'pending',
        response TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now','localtime')),
        updated_at TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')

    # 评论表（从CSV导入的评论摘要）
    c.execute('''CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        listing_id INTEGER NOT NULL,
        review_count INTEGER DEFAULT 0,
        last_review_date TEXT DEFAULT '',
        avg_rating REAL DEFAULT 0.0,
        FOREIGN KEY (listing_id) REFERENCES listings(id)
    )''')

    # 消息表（游客与房东通讯）
    c.execute('''CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id TEXT NOT NULL,
        sender_id TEXT NOT NULL,
        sender_name TEXT DEFAULT '',
        receiver_id TEXT NOT NULL,
        receiver_name TEXT DEFAULT '',
        listing_id TEXT DEFAULT '',
        listing_name TEXT DEFAULT '',
        content TEXT NOT NULL,
        is_read INTEGER DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (sender_id) REFERENCES users(id),
        FOREIGN KEY (receiver_id) REFERENCES users(id)
    )''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_messages_sender ON messages(sender_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_messages_receiver ON messages(receiver_id)")

    # 支付记录表
    c.execute('''CREATE TABLE IF NOT EXISTS payments (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        user_name TEXT DEFAULT '',
        listing_id TEXT DEFAULT '',
        listing_name TEXT DEFAULT '',
        amount REAL NOT NULL,
        original_amount REAL DEFAULT 0,
        points_used INTEGER DEFAULT 0,
        points_discount REAL DEFAULT 0,
        coupon_id TEXT DEFAULT '',
        coupon_discount REAL DEFAULT 0,
        currency TEXT DEFAULT 'USD',
        pay_method TEXT DEFAULT 'alipay',
        status TEXT DEFAULT 'pending',
        check_in TEXT DEFAULT '',
        check_out TEXT DEFAULT '',
        guests INTEGER DEFAULT 1,
        nights INTEGER DEFAULT 1,
        transaction_no TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now','localtime')),
        paid_at TEXT DEFAULT '',
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(status)")

    # VIP 会员表
    c.execute('''CREATE TABLE IF NOT EXISTS vip_members (
        id TEXT PRIMARY KEY,
        user_id TEXT UNIQUE NOT NULL,
        user_name TEXT DEFAULT '',
        vip_level TEXT DEFAULT 'normal',
        vip_type TEXT DEFAULT '',
        start_date TEXT DEFAULT '',
        expire_date TEXT DEFAULT '',
        points TEXT DEFAULT '0',
        created_at TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')

    # VIP 服务项目表
    c.execute('''CREATE TABLE IF NOT EXISTS vip_services (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        service_name TEXT NOT NULL,
        service_type TEXT DEFAULT '',
        description TEXT DEFAULT '',
        icon TEXT DEFAULT '',
        price REAL DEFAULT 0,
        is_free INTEGER DEFAULT 0,
        sort_order INTEGER DEFAULT 0
    )''')

    # VIP 服务订单表
    c.execute('''CREATE TABLE IF NOT EXISTS vip_service_orders (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        user_name TEXT DEFAULT '',
        service_name TEXT DEFAULT '',
        service_type TEXT DEFAULT '',
        status TEXT DEFAULT 'pending',
        contact TEXT DEFAULT '',
        detail TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now','localtime')),
        updated_at TEXT DEFAULT (datetime('now','localtime'))
    )''')

    # 客服消息表（平台客服与用户对话）
    c.execute('''CREATE TABLE IF NOT EXISTS support_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id TEXT NOT NULL,
        sender_id TEXT NOT NULL,
        sender_name TEXT DEFAULT '',
        sender_role TEXT DEFAULT '',
        receiver_id TEXT DEFAULT '',
        receiver_name TEXT DEFAULT '',
        content TEXT NOT NULL,
        is_read INTEGER DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now','localtime'))
    )''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_support_conv ON support_messages(conversation_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_support_receiver ON support_messages(receiver_id)")

    # VIP 服务初始数据
    c.execute("SELECT COUNT(*) FROM vip_services")
    if c.fetchone()[0] == 0:
        services = [
            ('专属客服', 'support', '一对一专属客服，优先响应', 'headset', 0, 1, 1),
            ('优惠券礼包', 'coupon', '每月专属优惠券礼包', 'ticket', 0, 1, 2),
            ('专车接送', 'car', '机场/车站专车接送服务', 'car', 29.99, 0, 3),
            ('接机服务', 'airport', '机场VIP接机+行李协助', 'plane', 19.99, 0, 4),
            ('延迟退房', 'checkout', '免费延迟退房至14:00', 'clock', 0, 1, 5),
            ('房型升级', 'upgrade', '预订时免费升级房型', 'arrow-up', 0, 1, 6),
            ('早餐服务', 'breakfast', '每日免费双人早餐', 'coffee', 15.00, 0, 7),
            ('行程定制', 'travel', '专属行程规划师定制行程', 'map', 49.99, 0, 8),
        ]
        c.executemany("INSERT INTO vip_services (service_name, service_type, description, icon, price, is_free, sort_order) VALUES (?,?,?,?,?,?,?)", services)

    # 兼容旧库：添加缺失列
    existing_cols = {row[1] for row in c.execute("PRAGMA table_info(payments)").fetchall()}
    for col, ddl in [
        ('original_amount', 'REAL DEFAULT 0'),
        ('points_used', 'INTEGER DEFAULT 0'),
        ('points_discount', 'REAL DEFAULT 0'),
        ('coupon_id', "TEXT DEFAULT ''"),
        ('coupon_discount', 'REAL DEFAULT 0'),
    ]:
        if col not in existing_cols:
            c.execute(f"ALTER TABLE payments ADD COLUMN {col} {ddl}")

    # 用户积分表
    c.execute('''CREATE TABLE IF NOT EXISTS user_points (
        user_id TEXT PRIMARY KEY,
        balance INTEGER DEFAULT 0,
        total_earned INTEGER DEFAULT 0,
        total_spent INTEGER DEFAULT 0,
        updated_at TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')

    # 积分流水
    c.execute('''CREATE TABLE IF NOT EXISTS point_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        change INTEGER NOT NULL,
        reason TEXT DEFAULT '',
        ref_id TEXT DEFAULT '',
        balance_after INTEGER DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_pointlog_user ON point_logs(user_id)")

    # 优惠券模板表（系统可发放的券）
    c.execute('''CREATE TABLE IF NOT EXISTS coupon_templates (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        type TEXT DEFAULT 'amount',
        value REAL NOT NULL,
        min_amount REAL DEFAULT 0,
        description TEXT DEFAULT '',
        valid_days INTEGER DEFAULT 30,
        active INTEGER DEFAULT 1
    )''')

    # 用户优惠券
    c.execute('''CREATE TABLE IF NOT EXISTS user_coupons (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        template_id TEXT NOT NULL,
        title TEXT NOT NULL,
        type TEXT DEFAULT 'amount',
        value REAL NOT NULL,
        min_amount REAL DEFAULT 0,
        description TEXT DEFAULT '',
        status TEXT DEFAULT 'unused',
        used_payment_id TEXT DEFAULT '',
        expire_at TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now','localtime')),
        used_at TEXT DEFAULT '',
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_usercoupon_user ON user_coupons(user_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_usercoupon_status ON user_coupons(status)")

    # 退款表
    c.execute('''CREATE TABLE IF NOT EXISTS refunds (
        id TEXT PRIMARY KEY,
        payment_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        amount REAL NOT NULL,
        reason TEXT DEFAULT '',
        status TEXT DEFAULT 'processing',
        refund_no TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now','localtime')),
        completed_at TEXT DEFAULT '',
        FOREIGN KEY (payment_id) REFERENCES payments(id),
        FOREIGN KEY (user_id) REFERENCES users(id)
    )''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_refund_user ON refunds(user_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_refund_payment ON refunds(payment_id)")

    # 公告表
    c.execute('''CREATE TABLE IF NOT EXISTS announcements (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        content TEXT NOT NULL,
        author TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now','localtime'))
    )''')

    # 预置优惠券模板
    c.execute("SELECT COUNT(*) FROM coupon_templates")
    if c.fetchone()[0] == 0:
        templates = [
            ('cpn_newuser50', '新用户立减券', 'amount', 50.0, 200.0, '满$200立减$50', 30),
            ('cpn_off10', '9折优惠券', 'percent', 10.0, 100.0, '满$100享9折，最高减$50', 30),
            ('cpn_off20', '8折优惠券', 'percent', 20.0, 300.0, '满$300享8折，最高减$80', 15),
            ('cpn_amt30', '满300减30', 'amount', 30.0, 300.0, '满$300立减$30', 60),
            ('cpn_amt100', '满500减100', 'amount', 100.0, 500.0, '满$500立减$100', 30),
        ]
        c.executemany("INSERT INTO coupon_templates (id, title, type, value, min_amount, description, valid_days) VALUES (?,?,?,?,?,?,?)", templates)
        print("已创建预置优惠券模板")

    # 插入预置演示账号（如果不存在）
    c.execute("SELECT COUNT(*) FROM users WHERE email='demo@airbnb.com'")
    if c.fetchone()[0] == 0:
        c.execute("INSERT INTO users (id, name, email, password, role, avatar) VALUES (?,?,?,?,?,?)",
                  ('user_001', '演示用户', 'demo@airbnb.com', hash_password('123456'), 'tourist', 'D'))
        c.execute("INSERT INTO users (id, name, email, password, role, avatar) VALUES (?,?,?,?,?,?)",
                  ('user_002', '房东小王', 'host@airbnb.com', hash_password('123456'), 'host', 'H'))
        c.execute("INSERT INTO users (id, name, email, password, role, avatar) VALUES (?,?,?,?,?,?)",
                  ('staff_001', '客服小李', 'staff@airbnb.com', hash_password('123456'), 'staff', 'S'))
        c.execute("INSERT INTO users (id, name, email, password, role, avatar) VALUES (?,?,?,?,?,?)",
                  ('staff_002', '运营经理', 'manager@airbnb.com', hash_password('123456'), 'staff', 'M'))
        # 初始积分
        c.execute("INSERT INTO user_points (user_id, balance, total_earned) VALUES (?,?,?)", ('user_001', 500, 500))
        c.execute("INSERT INTO user_points (user_id, balance, total_earned) VALUES (?,?,?)", ('user_002', 500, 500))
        print("已创建预置演示账号")
    else:
        # 确保staff账号role正确（可能被房东审核修改了）
        c.execute("UPDATE users SET role='staff' WHERE id IN ('staff_001','staff_002') AND role!='staff'")

    conn.commit()
    conn.close()
    print("数据库初始化完成")

def hash_password(password, salt=None):
    """PBKDF2-HMAC-SHA256 + 随机salt。返回格式: salt:hash"""
    import secrets
    if salt is None:
        salt = secrets.token_bytes(16)
    elif isinstance(salt, str):
        salt = bytes.fromhex(salt)
    pw_hash = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 100000).hex()
    return salt.hex() + ':' + pw_hash

def verify_password(password, stored_hash):
    """验证密码。stored_hash 格式: salt_hex:hash_hex 或旧格式纯hash"""
    if ':' in stored_hash:
        salt_hex, pw_hash = stored_hash.split(':', 1)
        computed = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt_hex), 100000).hex()
        return computed == pw_hash
    else:
        # 旧格式兼容：固定salt
        old_hash = hashlib.pbkdf2_hmac('sha256', password.encode(), b'airbnb_salt_v1', 100000).hex()
        return old_hash == stored_hash

# 初始化数据库
init_db()

# ========== 数据加载 ==========
print("正在加载房源数据...")
df_listings = pd.read_csv(LISTINGS_PATH, low_memory=False)
print(f"已加载 {len(df_listings)} 条房源")

# 加载分析结果
with open(ANALYSIS_PATH, 'r', encoding='utf-8') as f:
    analysis = json.load(f)

# ========== 数据清洗 ==========
def clean_price(x):
    if pd.isna(x):
        return 0.0
    if isinstance(x, str):
        x = x.replace('$', '').replace(',', '').strip()
        try:
            return float(x)
        except (ValueError, TypeError):
            return 0.0
    return float(x)

df_listings['price_num'] = df_listings['price'].apply(clean_price)
df_listings = df_listings[df_listings['price_num'] > 0].copy()

# 填充数值缺失值
for col in ['accommodates', 'bedrooms', 'bathrooms', 'beds', 'review_scores_rating', 'number_of_reviews']:
    if col in df_listings.columns:
        df_listings[col] = pd.to_numeric(df_listings[col], errors='coerce').fillna(0).astype(int)

# 日历数据 - 加载预聚合摘要
print("正在加载日历摘要数据...")
calendar_agg = pd.read_csv(CALENDAR_SUMMARY_PATH, low_memory=False)

# 加载月度日历数据（用于日历API）
print("正在加载月度日历数据...")
calendar_monthly = pd.read_csv(CALENDAR_MONTHLY_PATH, low_memory=False)

# 评论数据 - 加载预聚合摘要
print("正在加载评论摘要数据...")
review_agg = pd.read_csv(REVIEWS_SUMMARY_PATH, low_memory=False)
total_reviews_count = int(review_agg['review_count'].sum()) if 'review_count' in review_agg.columns else 411371

# 合并数据
df_listings = df_listings.merge(calendar_agg, left_on='id', right_on='listing_id', how='left')
df_listings = df_listings.merge(review_agg, left_on='id', right_on='listing_id', how='left')

# 解析 amenities
def parse_amenities(x):
    if pd.isna(x):
        return []
    try:
        ams = ast.literal_eval(x) if isinstance(x, str) else x
        return ams if isinstance(ams, list) else []
    except (ValueError, SyntaxError, TypeError):
        return []

df_listings['amenities_list'] = df_listings['amenities'].apply(parse_amenities)

# ========== 图片生成（本地 SVG 房间插画，100% 无外部内容污染） ==========

# 5 套配色方案，每套 6 种颜色
COLOR_SCHEMES = [
    # warm beige
    {'wall':'#F5EBDD', 'floor':'#C9A782', 'primary':'#8B6F47', 'secondary':'#3F2E1E', 'accent':'#E07856', 'soft':'#FFF7EE'},
    # cool blue
    {'wall':'#E3EDF5', 'floor':'#7B9AAE', 'primary':'#3D5A6C', 'secondary':'#1F2F3D', 'accent':'#F5B341', 'soft':'#F4FAFF'},
    # modern grey
    {'wall':'#ECECEC', 'floor':'#9E9E9E', 'primary':'#3D3D3D', 'secondary':'#1A1A1A', 'accent':'#E84C4C', 'soft':'#FAFAFA'},
    # earthy green
    {'wall':'#E5EBDD', 'floor':'#A89968', 'primary':'#56684A', 'secondary':'#2E3B2A', 'accent':'#D9744F', 'soft':'#F6F8F0'},
    # blush pink
    {'wall':'#F8E5E2', 'floor':'#C58F8C', 'primary':'#7C4F4F', 'secondary':'#3D2424', 'accent':'#5C8A8A', 'soft':'#FFF6F5'},
    # navy gold
    {'wall':'#DEE3EC', 'floor':'#7C7E91', 'primary':'#243A5E', 'secondary':'#101A2E', 'accent':'#D4A24C', 'soft':'#F2F4FA'},
]

def _svg_living_room(c, seed):
    """整租公寓客厅插画"""
    has_painting = (seed >> 1) & 1
    plant_h = 50 + ((seed >> 2) & 3) * 10
    cushion1 = c['accent']
    cushion2 = c['secondary']
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400" preserveAspectRatio="xMidYMid slice">
<rect width="600" height="280" fill="{c['wall']}"/>
<rect y="280" width="600" height="120" fill="{c['floor']}"/>
<!-- baseboard -->
<rect y="278" width="600" height="6" fill="{c['secondary']}" opacity=".3"/>
<!-- window -->
<rect x="50" y="50" width="170" height="180" fill="{c['soft']}" stroke="{c['secondary']}" stroke-width="5"/>
<line x1="135" y1="50" x2="135" y2="230" stroke="{c['secondary']}" stroke-width="4"/>
<line x1="50" y1="140" x2="220" y2="140" stroke="{c['secondary']}" stroke-width="4"/>
<rect x="55" y="55" width="75" height="80" fill="#BFE2FA" opacity=".7"/>
<rect x="140" y="55" width="75" height="80" fill="#BFE2FA" opacity=".7"/>
<rect x="55" y="145" width="75" height="80" fill="#BFE2FA" opacity=".5"/>
<rect x="140" y="145" width="75" height="80" fill="#BFE2FA" opacity=".5"/>
<!-- painting -->
{f'<rect x="380" y="80" width="140" height="90" fill="{c["accent"]}" stroke="{c["secondary"]}" stroke-width="3"/><circle cx="425" cy="115" r="15" fill="{c["soft"]}"/><polygon points="450,160 480,120 520,160" fill="{c["secondary"]}" opacity=".5"/>' if has_painting else f'<circle cx="450" cy="120" r="55" fill="{c["accent"]}" opacity=".3"/><circle cx="450" cy="120" r="35" fill="{c["accent"]}" opacity=".5"/>'}
<!-- sofa -->
<rect x="240" y="245" width="280" height="70" rx="14" fill="{c['primary']}"/>
<rect x="240" y="220" width="280" height="40" rx="14" fill="{c['secondary']}"/>
<rect x="240" y="220" width="14" height="100" rx="6" fill="{c['secondary']}"/>
<rect x="506" y="220" width="14" height="100" rx="6" fill="{c['secondary']}"/>
<rect x="265" y="225" width="55" height="35" rx="8" fill="{cushion1}"/>
<rect x="335" y="225" width="55" height="35" rx="8" fill="{cushion2}"/>
<rect x="405" y="225" width="55" height="35" rx="8" fill="{cushion1}"/>
<!-- table -->
<rect x="305" y="335" width="160" height="14" rx="3" fill="{c['secondary']}"/>
<rect x="315" y="349" width="6" height="32" fill="{c['secondary']}"/>
<rect x="449" y="349" width="6" height="32" fill="{c['secondary']}"/>
<rect x="335" y="325" width="40" height="10" rx="2" fill="{c['accent']}"/>
<!-- plant -->
<rect x="540" y="280" width="40" height="50" fill="{c['secondary']}"/>
<ellipse cx="560" cy="270" rx="35" ry="{plant_h}" fill="#5A8C4A"/>
<ellipse cx="545" cy="245" rx="18" ry="30" fill="#6BA055"/>
<ellipse cx="575" cy="250" rx="16" ry="28" fill="#4A7A3A"/>
<!-- floor lamp -->
<circle cx="40" cy="260" r="4" fill="{c['secondary']}"/>
<line x1="40" y1="265" x2="40" y2="320" stroke="{c['secondary']}" stroke-width="3"/>
<polygon points="20,265 60,265 50,235 30,235" fill="{c['accent']}"/>
</svg>'''

def _svg_bedroom(c, seed):
    """私人房间卧室插画"""
    blanket = c['accent']
    art = (seed >> 1) & 1
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400" preserveAspectRatio="xMidYMid slice">
<rect width="600" height="280" fill="{c['wall']}"/>
<rect y="280" width="600" height="120" fill="{c['floor']}"/>
<rect y="278" width="600" height="6" fill="{c['secondary']}" opacity=".3"/>
<!-- window -->
<rect x="430" y="60" width="130" height="170" fill="{c['soft']}" stroke="{c['secondary']}" stroke-width="5"/>
<line x1="495" y1="60" x2="495" y2="230" stroke="{c['secondary']}" stroke-width="4"/>
<rect x="435" y="65" width="58" height="160" fill="#BFE2FA" opacity=".6"/>
<rect x="497" y="65" width="58" height="160" fill="#BFE2FA" opacity=".6"/>
<!-- decoration -->
{f'<rect x="120" y="80" width="120" height="80" fill="{c["accent"]}" stroke="{c["secondary"]}" stroke-width="3"/><circle cx="160" cy="115" r="12" fill="{c["soft"]}"/><polygon points="180,150 215,110 245,150" fill="{c["secondary"]}" opacity=".4"/>' if art else f'<rect x="100" y="90" width="180" height="60" rx="8" fill="{c["secondary"]}" opacity=".15"/><circle cx="140" cy="120" r="22" fill="{c["accent"]}"/><circle cx="200" cy="120" r="18" fill="{c["primary"]}" opacity=".7"/><circle cx="250" cy="120" r="14" fill="{c["accent"]}" opacity=".6"/>'}
<!-- headboard -->
<rect x="80" y="160" width="320" height="90" rx="14" fill="{c['primary']}"/>
<rect x="90" y="170" width="300" height="70" rx="10" fill="{c['secondary']}" opacity=".25"/>
<!-- bed frame -->
<rect x="80" y="240" width="320" height="80" fill="{c['secondary']}"/>
<!-- mattress -->
<rect x="90" y="240" width="300" height="20" fill="{c['soft']}"/>
<!-- pillows -->
<rect x="105" y="215" width="120" height="35" rx="10" fill="{c['soft']}" stroke="{c['secondary']}" stroke-width="2"/>
<rect x="245" y="215" width="120" height="35" rx="10" fill="{c['soft']}" stroke="{c['secondary']}" stroke-width="2"/>
<!-- blanket -->
<rect x="80" y="270" width="320" height="60" fill="{blanket}"/>
<rect x="80" y="270" width="320" height="10" fill="{c['secondary']}" opacity=".2"/>
<!-- nightstand -->
<rect x="20" y="245" width="60" height="80" fill="{c['secondary']}"/>
<rect x="25" y="280" width="50" height="3" fill="{c['soft']}" opacity=".3"/>
<!-- lamp -->
<polygon points="35,235 65,235 60,205 40,205" fill="{c['accent']}"/>
<rect x="48" y="235" width="4" height="10" fill="{c['secondary']}"/>
<!-- rug -->
<ellipse cx="300" cy="370" rx="200" ry="20" fill="{c['accent']}" opacity=".4"/>
</svg>'''

def _svg_hostel(c, seed):
    """合住房间插画（上下铺）"""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 400" preserveAspectRatio="xMidYMid slice">
<rect width="600" height="280" fill="{c['wall']}"/>
<rect y="280" width="600" height="120" fill="{c['floor']}"/>
<rect y="278" width="600" height="6" fill="{c['secondary']}" opacity=".3"/>
<!-- window -->
<rect x="380" y="50" width="160" height="160" fill="{c['soft']}" stroke="{c['secondary']}" stroke-width="5"/>
<line x1="460" y1="50" x2="460" y2="210" stroke="{c['secondary']}" stroke-width="4"/>
<line x1="380" y1="130" x2="540" y2="130" stroke="{c['secondary']}" stroke-width="4"/>
<rect x="385" y="55" width="71" height="70" fill="#BFE2FA" opacity=".6"/>
<rect x="464" y="55" width="71" height="70" fill="#BFE2FA" opacity=".6"/>
<rect x="385" y="135" width="71" height="70" fill="#BFE2FA" opacity=".5"/>
<rect x="464" y="135" width="71" height="70" fill="#BFE2FA" opacity=".5"/>
<!-- bunk frame posts -->
<rect x="60" y="60" width="10" height="270" fill="{c['primary']}"/>
<rect x="290" y="60" width="10" height="270" fill="{c['primary']}"/>
<!-- top bunk -->
<rect x="60" y="80" width="240" height="20" fill="{c['primary']}"/>
<rect x="70" y="100" width="220" height="40" fill="{c['secondary']}"/>
<rect x="70" y="100" width="220" height="14" fill="{c['soft']}"/>
<rect x="80" y="85" width="60" height="20" rx="6" fill="{c['soft']}" stroke="{c['secondary']}" stroke-width="1.5"/>
<rect x="150" y="85" width="60" height="20" rx="6" fill="{c['soft']}" stroke="{c['secondary']}" stroke-width="1.5"/>
<rect x="70" y="115" width="220" height="25" fill="{c['accent']}"/>
<!-- ladder -->
<rect x="300" y="80" width="4" height="220" fill="{c['secondary']}"/>
<rect x="300" y="120" width="32" height="4" fill="{c['secondary']}"/>
<rect x="300" y="170" width="32" height="4" fill="{c['secondary']}"/>
<rect x="300" y="220" width="32" height="4" fill="{c['secondary']}"/>
<rect x="328" y="80" width="4" height="220" fill="{c['secondary']}"/>
<!-- bottom bunk -->
<rect x="60" y="220" width="240" height="20" fill="{c['primary']}"/>
<rect x="70" y="240" width="220" height="40" fill="{c['secondary']}"/>
<rect x="70" y="240" width="220" height="14" fill="{c['soft']}"/>
<rect x="80" y="225" width="60" height="20" rx="6" fill="{c['soft']}" stroke="{c['secondary']}" stroke-width="1.5"/>
<rect x="150" y="225" width="60" height="20" rx="6" fill="{c['soft']}" stroke="{c['secondary']}" stroke-width="1.5"/>
<rect x="70" y="255" width="220" height="25" fill="{c['accent']}"/>
<!-- locker -->
<rect x="370" y="220" width="100" height="120" fill="{c['primary']}"/>
<line x1="420" y1="220" x2="420" y2="340" stroke="{c['secondary']}" stroke-width="2"/>
<circle cx="410" cy="280" r="3" fill="{c['accent']}"/>
<circle cx="430" cy="280" r="3" fill="{c['accent']}"/>
<!-- side table with lamp -->
<rect x="500" y="270" width="60" height="70" fill="{c['secondary']}"/>
<polygon points="515,265 545,265 540,245 520,245" fill="{c['accent']}"/>
</svg>'''

def render_listing_svg(listing_id, room_type):
    seed = abs(int(listing_id))
    scheme = COLOR_SCHEMES[seed % len(COLOR_SCHEMES)]
    if 'Entire' in room_type:
        return _svg_living_room(scheme, seed)
    if 'Shared' in room_type:
        return _svg_hostel(scheme, seed)
    # 默认私人房间
    return _svg_bedroom(scheme, seed)

# 房型缓存：避免每次查 dataframe
_listing_room_type = {}

@app.route('/api/listing-img/<int:listing_id>.svg')
def serve_listing_image(listing_id):
    rt = _listing_room_type.get(listing_id, 'Entire home/apt')
    svg = render_listing_svg(listing_id, rt)
    return Response(svg, mimetype='image/svg+xml',
                    headers={'Cache-Control': 'public, max-age=86400'})

# 主图：loremflickr 真实照片
# 标签必须强制 "interior/room" 类组合，避免命中带人物的家具照
# 加载失败时前端 onerror 会兜底到 /api/listing-img/<id>.svg
ENTIRE_TAG_POOLS = [
    'apartment,interior', 'livingroom,interior', 'kitchen,interior',
    'loft,interior', 'studio,interior', 'condo,interior',
    'flat,interior', 'duplex,interior', 'penthouse,interior',
    'diningroom,interior', 'livingroom,modern', 'kitchen,modern',
    'apartment,modern', 'loft,modern', 'livingroom,scandinavian',
    'kitchen,scandinavian', 'apartment,scandinavian',
]
PRIVATE_TAG_POOLS = [
    'bedroom,interior', 'bedroom,modern', 'bedroom,cozy',
    'masterbedroom,interior', 'guestroom,interior',
    'bedroom,scandinavian', 'bedroom,minimalist',
    'bedroom,decor', 'bedroom,design', 'bedroom,luxury',
]
SHARED_TAG_POOLS = [
    'hostel,interior', 'dormitory,interior',
    'bunkbed,interior', 'bunkbed,room',
    'hostel,room', 'dormitory,room',
]

def get_listing_image_url(row):
    """优先使用本地房源图片，loremflickr 作为备用"""
    listing_id = int(row.get('id', 0) or 0)
    room_type = str(row.get('room_type', ''))
    # 根据房型选择本地图片编号范围
    if 'Entire' in room_type:
        img_idx = (listing_id % 4) + 1  # 1-4
    elif 'Private' in room_type:
        img_idx = (listing_id % 4) + 5  # 5-8
    elif 'Shared' in room_type:
        img_idx = (listing_id % 4) + 9  # 9-12
    else:
        img_idx = (listing_id % 4) + 1
    local_path = os.path.join(BASE_DIR, 'static', 'images', 'listings', f'listing_{img_idx}.jpg')
    if os.path.exists(local_path):
        return f'/static/images/listings/listing_{img_idx}.jpg'
    # 备用：loremflickr
    if 'Entire' in room_type:
        pools = ENTIRE_TAG_POOLS
    elif 'Private' in room_type:
        pools = PRIVATE_TAG_POOLS
    elif 'Shared' in room_type:
        pools = SHARED_TAG_POOLS
    else:
        pools = ENTIRE_TAG_POOLS
    seed = (listing_id * 2654435761) & 0xFFFFFFFF
    pool_idx = (seed >> 16) % len(pools)
    tags = pools[pool_idx]
    return f"https://loremflickr.com/600/400/{tags}/all?lock={listing_id}"

# 预生成图片URL映射
print("正在生成房源图片URL映射...")
image_url_map = {}
for _, row in df_listings.iterrows():
    lid_int = int(row['id'])
    lid = str(lid_int)
    _listing_room_type[lid_int] = str(row.get('room_type', ''))
    image_url_map[lid] = get_listing_image_url(row)

# ========== API 路由 ==========

@app.route('/')
def index():
    """主页 - 全新视觉首页"""
    return send_from_directory(os.path.join(BASE_DIR, 'static'), 'index.html')

@app.route('/app')
def app_page():
    """应用主页面"""
    return send_from_directory(os.path.join(BASE_DIR, 'static'), 'airbnb_system.html')

@app.route('/api/stats')
def get_stats():
    """获取全局统计数据"""
    stats = {
        'total_listings': len(df_listings),
        'total_reviews': analysis.get('review_count_stats', {}).get('total_reviews', 411371),
        'districts': len(analysis.get('district_stats', {})),
        'avg_rating': round(float(df_listings['review_scores_rating'].mean()), 2),
        'superhost_count': analysis.get('superhost_stats', {}).get('count', 0),
        'price_range': analysis.get('price_range', {}),
        'calendar_stats': analysis.get('calendar_stats', {})
    }
    return jsonify(stats)

@app.route('/api/districts')
def get_districts():
    """获取所有区域列表"""
    districts = df_listings['neighbourhood_cleansed'].value_counts().head(20).reset_index()
    districts.columns = ['name', 'count']
    return jsonify(districts.to_dict('records'))

@app.route('/api/room-types')
def get_room_types():
    """获取房型列表"""
    room_types = df_listings['room_type'].value_counts().reset_index()
    room_types.columns = ['name', 'count']
    type_map = {
        'Entire home/apt': '整租房源',
        'Private room': '私人房间',
        'Shared room': '合住房间'
    }
    room_types['label'] = room_types['name'].map(type_map).fillna(room_types['name'])
    return jsonify(room_types.to_dict('records'))

@app.route('/api/listings')
def get_listings():
    """获取房源列表（支持筛选、分页）"""
    # 筛选参数
    district = request.args.get('district', '')
    search = request.args.get('search', '')
    room_type = request.args.get('room_type', '')
    # 安全修复：价格和分页参数添加 try/except 防止恶意输入 (VULN-14)
    try:
        min_price = float(request.args.get('min_price', 0))
    except (ValueError, TypeError):
        min_price = 0.0
    try:
        max_price = float(request.args.get('max_price', 9999))
    except (ValueError, TypeError):
        max_price = 9999.0
    try:
        min_accommodates = int(request.args.get('min_accommodates', 0))
    except (ValueError, TypeError):
        min_accommodates = 0
    try:
        min_rating = float(request.args.get('min_rating', 0))
    except (ValueError, TypeError):
        min_rating = 0.0
    sort_by = request.args.get('sort_by', 'rating')
    try:
        page = int(request.args.get('page', 1))
    except (ValueError, TypeError):
        page = 1
    try:
        per_page = int(request.args.get('per_page', 12))
    except (ValueError, TypeError):
        per_page = 12
    per_page = min(per_page, 100)
    per_page = max(per_page, 1)  # 防止 per_page=0 导致除零错误

    # 过滤
    filtered = df_listings.copy()
    if district:
        filtered = filtered[filtered['neighbourhood_cleansed'] == district]
    if room_type:
        filtered = filtered[filtered['room_type'] == room_type]
    filtered = filtered[(filtered['price_num'] >= min_price) & (filtered['price_num'] <= max_price)]
    if min_accommodates > 0:
        filtered = filtered[filtered['accommodates'] >= min_accommodates]
    if min_rating > 0:
        filtered = filtered[filtered['review_scores_rating'] >= min_rating]

    # 搜索过滤
    if search:
        search_lower = search.lower()
        mask = filtered['name'].str.lower().str.contains(search_lower, na=False) | \
                filtered['neighbourhood_cleansed'].str.lower().str.contains(search_lower, na=False) | \
                filtered['description'].str.lower().str.contains(search_lower, na=False, regex=False)
        filtered = filtered[mask]

    # 排序
    if sort_by == 'price_low':
        filtered = filtered.sort_values('price_num', ascending=True)
    elif sort_by == 'price_high':
        filtered = filtered.sort_values('price_num', ascending=False)
    elif sort_by == 'reviews':
        filtered = filtered.sort_values('number_of_reviews', ascending=False)
    else:
        filtered = filtered.sort_values('review_scores_rating', ascending=False)

    total = len(filtered)
    start = (page - 1) * per_page
    end = start + per_page
    page_data = filtered.iloc[start:end]

    # 构建返回数据
    listings = []
    for _, row in page_data.iterrows():
        listings.append({
            'id': int(row['id']),
            'name': str(row.get('name', ''))[:80],
            'description': str(row.get('summary', ''))[:200] if pd.notna(row.get('summary')) else '',
            'price': round(float(row['price_num']), 0),
            'district': str(row.get('neighbourhood_cleansed', '')),
            'room_type': str(row.get('room_type', '')),
            'room_type_label': {
                'Entire home/apt': '整租房源',
                'Private room': '私人房间',
                'Shared room': '合住房间'
            }.get(row.get('room_type', ''), str(row.get('room_type', ''))),
            'accommodates': int(row.get('accommodates', 0)),
            'bedrooms': int(row.get('bedrooms', 0)),
            'bathrooms': int(row.get('bathrooms', 0)),
            'beds': int(row.get('beds', 0)),
            'rating': round(float(row.get('review_scores_rating', 0)), 2),
            'reviews': int(row.get('number_of_reviews', 0)),
            'superhost': str(row.get('host_is_superhost', '')) == 't',
            'property_type': str(row.get('property_type', '')),
            'image': image_url_map.get(str(row['id']), ''),
            'amenities': row.get('amenities_list', [])[:10],
            'availability_rate': round(float(row.get('availability_rate', 0)), 2),
            'cal_avg_price': round(float(row.get('cal_avg_price', 0)), 0) if pd.notna(row.get('cal_avg_price')) else None,
            'latitude': float(row.get('latitude', 0)) if pd.notna(row.get('latitude')) else None,
            'longitude': float(row.get('longitude', 0)) if pd.notna(row.get('longitude')) else None,
        })

    return jsonify({
        'listings': listings,
        'total': total,
        'page': page,
        'per_page': per_page,
        'total_pages': max(1, (total + per_page - 1) // per_page)
    })

@app.route('/api/listing/<int:listing_id>')
def get_listing_detail(listing_id):
    """获取房源详情"""
    row = df_listings[df_listings['id'] == listing_id]
    if row.empty:
        return jsonify({'error': f'房源 ID {listing_id} 不存在'}), 404

    row = row.iloc[0]
    detail = {
        'id': int(row['id']),
        'name': str(row.get('name', '')),
        'description': str(row.get('description', '')) if pd.notna(row.get('description')) else '',
        'summary': str(row.get('summary', '')) if pd.notna(row.get('summary')) else '',
        'space': str(row.get('space', '')) if pd.notna(row.get('space')) else '',
        'price': round(float(row['price_num']), 0),
        'district': str(row.get('neighbourhood_cleansed', '')),
        'neighbourhood': str(row.get('neighbourhood_cleansed', '')),
        'room_type': str(row.get('room_type', '')),
        'property_type': str(row.get('property_type', '')),
        'accommodates': int(row.get('accommodates', 0)),
        'bedrooms': int(row.get('bedrooms', 0)),
        'bathrooms': int(row.get('bathrooms', 0)),
        'beds': int(row.get('beds', 0)),
        'bed_type': '',
        'rating': round(float(row.get('review_scores_rating', 0)), 2),
        'accuracy': round(float(row.get('review_scores_accuracy', 0)), 2),
        'cleanliness': round(float(row.get('review_scores_cleanliness', 0)), 2),
        'checkin': round(float(row.get('review_scores_checkin', 0)), 2),
        'communication': round(float(row.get('review_scores_communication', 0)), 2),
        'location_score': round(float(row.get('review_scores_location', 0)), 2),
        'value_score': round(float(row.get('review_scores_value', 0)), 2),
        'reviews': int(row.get('number_of_reviews', 0)),
        'superhost': str(row.get('host_is_superhost', '')) == 't',
        'host_name': str(row.get('host_name', '')),
        'host_since': '',
        'host_response_time': '',
        'host_response_rate': '',
        'image': image_url_map.get(str(row['id']), ''),
        'images': {
            'thumbnail': '',
            'medium': '',
            'picture': '',
        },
        'amenities': row.get('amenities_list', []),
        'street': '',
        'city': 'Barcelona',
        'country': 'Spain',
        'latitude': float(row.get('latitude', 0)),
        'longitude': float(row.get('longitude', 0)),
        'minimum_nights': int(row.get('minimum_nights', 0)),
        'maximum_nights': int(row.get('maximum_nights', 0)),
        'instant_bookable': str(row.get('instant_bookable', '')) == 't',
        'cancellation_policy': str(row.get('cancellation_policy', '')),
        'availability_30': int(row.get('availability_30', 0)),
        'availability_60': int(row.get('availability_60', 0)),
        'availability_90': int(row.get('availability_90', 0)),
        'availability_365': int(row.get('availability_365', 0)),
        'availability_rate': round(float(row.get('availability_rate', 0)), 2),
        'cal_avg_price': round(float(row.get('cal_avg_price', 0)), 0) if pd.notna(row.get('cal_avg_price')) else None,
        'review_count': int(row.get('review_count', 0)) if pd.notna(row.get('review_count')) else 0,
    }
    return jsonify(detail)

@app.route('/api/recommend', methods=['POST'])
def recommend():
    """推荐房源"""
    data = request.json or {}
    district = data.get('district', '')
    room_type = data.get('room_type', '')
    max_price = float(data.get('max_price', 500))
    min_accommodates = int(data.get('min_accommodates', 1))
    method = data.get('method', 'hybrid')

    filtered = df_listings.copy()
    if district:
        filtered = filtered[filtered['neighbourhood_cleansed'] == district]
    if room_type:
        filtered = filtered[filtered['room_type'] == room_type]
    filtered = filtered[filtered['price_num'] <= max_price]
    if min_accommodates > 0:
        filtered = filtered[filtered['accommodates'] >= min_accommodates]

    # 综合评分
    filtered = filtered.copy()
    filtered['score'] = (
        filtered['review_scores_rating'] * 0.4 +
        filtered['number_of_reviews'].clip(upper=500) / 500 * 30 +
        (1 - filtered['price_num'].clip(upper=500) / 500) * 30
    )
    filtered = filtered.sort_values('score', ascending=False).head(20)

    listings = []
    for _, row in filtered.iterrows():
        listings.append({
            'id': int(row['id']),
            'name': str(row.get('name', ''))[:80],
            'price': round(float(row['price_num']), 0),
            'district': str(row.get('neighbourhood_cleansed', '')),
            'room_type': str(row.get('room_type', '')),
            'room_type_label': {
                'Entire home/apt': '整租房源',
                'Private room': '私人房间',
                'Shared room': '合住房间'
            }.get(row.get('room_type', ''), ''),
            'accommodates': int(row.get('accommodates', 0)),
            'bedrooms': int(row.get('bedrooms', 0)),
            'rating': round(float(row.get('review_scores_rating', 0)), 2),
            'reviews': int(row.get('number_of_reviews', 0)),
            'superhost': str(row.get('host_is_superhost', '')) == 't',
            'image': image_url_map.get(str(row['id']), ''),
            'score': round(float(row.get('score', 0)), 2),
        })

    return jsonify({'listings': listings, 'total': len(listings)})

@app.route('/api/predict', methods=['POST'])
def predict_price():
    """智能定价"""
    data = request.json or {}
    district = data.get('district', 'Eixample')
    room_type = data.get('room_type', 'Entire home/apt')
    accommodates = int(data.get('accommodates', 4))
    bedrooms = int(data.get('bedrooms', 2))
    bathrooms = int(data.get('bathrooms', 1))
    beds = int(data.get('beds', 2))
    amenities = data.get('amenities', [])

    # 基于真实数据计算
    district_data = df_listings[df_listings['neighbourhood_cleansed'] == district]
    similar_data = district_data[district_data['room_type'] == room_type]

    # 区域均价
    area_avg = round(float(district_data['price_num'].mean()), 0) if len(district_data) > 0 else 80
    # 同类均价
    similar_avg = round(float(similar_data['price_num'].mean()), 0) if len(similar_data) > 0 else area_avg
    # 区域中位数
    area_median = round(float(district_data['price_num'].median()), 0) if len(district_data) > 0 else 75

    # 房型系数
    room_type_factor = {
        'Entire home/apt': 1.3,
        'Private room': 0.7,
        'Shared room': 0.5
    }.get(room_type, 1.0)

    # 预测价格
    predicted = area_median * room_type_factor
    predicted += (accommodates - 2) * 8
    predicted += (bedrooms - 1) * 12
    predicted += (bathrooms - 1) * 10
    predicted += len(amenities) * 3
    predicted = max(15, round(predicted))

    # 百分位
    if len(district_data) > 0:
        percentile = round(float((district_data['price_num'] < predicted).mean() * 100), 0)
    else:
        percentile = 50

    # 建议价格范围
    conservative = round(predicted * 0.85)
    aggressive = round(predicted * 1.15)

    # 建议文案
    if predicted < area_avg * 0.85:
        suggestion = {'type': 'low', 'text': f'您的定价低于区域均价{round((1 - predicted/area_avg) * 100)}%，可适当提高以增加收益'}
    elif predicted > area_avg * 1.15:
        suggestion = {'type': 'high', 'text': f'您的定价高于区域均价{round((predicted/area_avg - 1) * 100)}%，建议突出房源亮点以提升竞争力'}
    else:
        suggestion = {'type': 'good', 'text': '您的定价在合理范围内，符合市场预期'}

    return jsonify({
        'predicted_price': predicted,
        'area_avg': area_avg,
        'similar_avg': similar_avg,
        'percentile': percentile,
        'conservative': conservative,
        'aggressive': aggressive,
        'suggestion': suggestion,
        'district_count': len(district_data),
        'similar_count': len(similar_data)
    })

@app.route('/api/calendar/<int:listing_id>')
def get_calendar(listing_id):
    """获取房源日历数据（可用性和价格趋势）"""
    cal_data = calendar_monthly[calendar_monthly['listing_id'] == listing_id].copy()
    if cal_data.empty:
        return jsonify({'error': '未找到日历数据'}), 404

    # 获取该房源的汇总数据
    summary = calendar_agg[calendar_agg['listing_id'] == listing_id]

    monthly = cal_data[['month', 'avg_price', 'available_days', 'total_days', 'availability_rate']].to_dict('records')

    return jsonify({
        'listing_id': listing_id,
        'monthly': monthly,
        'total_available': int(summary['available_days'].values[0]) if not summary.empty else 0,
        'avg_price': round(float(summary['cal_avg_price'].values[0]), 0) if not summary.empty else 0
    })

@app.route('/api/upload_listing', methods=['POST'])
def upload_listing():
    """上传新房源"""
    data = request.json or {}
    # 验证必填字段
    required = ['name', 'description', 'room_type', 'district', 'price']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'缺少必填字段: {field}'}), 400

    new_id = int(df_listings['id'].max()) + 1 if len(df_listings) > 0 else 1
    return jsonify({
        'success': True,
        'message': '房源发布成功，等待审核',
        'listing_id': new_id
    })

# ========== 用户系统（SQLite）==========

@app.route('/api/register', methods=['POST'])
@rate_limit(max_requests=10, window_seconds=60)
def register():
    """用户注册"""
    data = request.json or {}
    email = data.get('email', '').strip().lower()
    name = data.get('name', '').strip()
    password = data.get('password', '')
    # 安全修复：强制注册角色为游客，防止用户自选角色提权 (VULN-03)
    role = 'tourist'

    if not email or not name or not password:
        return jsonify({'error': '请填写所有必填字段'}), 400
    # 安全修复：增强邮箱验证，使用正则表达式 (VULN-14)
    import re as _re
    if not _re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email):
        return jsonify({'error': '请输入有效的邮箱地址'}), 400
    if len(password) < 6:
        return jsonify({'error': '密码长度至少6位'}), 400
    # 安全修复：密码复杂度要求，至少6位且包含字母和数字 (VULN-14)
    if not _re.search(r'[a-zA-Z]', password) or not _re.search(r'\d', password):
        return jsonify({'error': '密码必须包含字母和数字'}), 400

    db = get_db()
    try:
        user_id = 'user_' + str(uuid.uuid4())[:8]
        avatar = name[0].upper() if name else 'U'
        db.execute("INSERT INTO users (id, name, email, password, role, avatar) VALUES (?,?,?,?,?,?)",
                   (user_id, name, email, hash_password(password), role, avatar))
        # 注册赠送200积分
        db.execute("INSERT INTO user_points (user_id, balance, total_earned) VALUES (?,?,?)", (user_id, 200, 200))
        db.execute("INSERT INTO point_logs (user_id, change, reason, balance_after) VALUES (?,?,?,?)",
                   (user_id, 200, '注册奖励', 200))
        db.commit()
        return jsonify({
            'success': True,
            'message': '注册成功',
            'user': {
                'id': user_id,
                'name': name,
                'email': email,
                'role': role,
                'avatar': avatar
            }
        })
    except sqlite3.IntegrityError:
        return jsonify({'error': '该邮箱已被注册'}), 400

@app.route('/api/login', methods=['POST'])
@rate_limit(max_requests=10, window_seconds=60)
def login():
    """用户登录"""
    data = request.json or {}
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')

    if not email or not password:
        return jsonify({'error': '请输入邮箱和密码'}), 400

    # 基于email的速率限制：防止对同一账号的暴力破解
    email_key = f"login_email:{email}"
    now = time.time()
    email_entry = _rate_limit_store.get(email_key)
    if email_entry is None or (now - email_entry['window_start']) >= 60:
        _rate_limit_store[email_key] = {'count': 1, 'window_start': now}
    else:
        email_entry['count'] += 1
        if email_entry['count'] > 10:
            return jsonify({'error': '该账号登录尝试过于频繁，请稍后再试'}), 429

    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not user or not verify_password(password, user['password']):
        return jsonify({'error': '邮箱或密码错误'}), 401

    return jsonify({
        'success': True,
        'user': {
            'id': user['id'],
            'name': user['name'],
            'email': user['email'],
            'role': user['role'],
            'avatar': user['avatar']
        }
    })

@app.route('/api/user/<user_id>')
def get_user(user_id):
    """获取用户信息"""
    db = get_db()
    user = db.execute("SELECT id, name, email, role, avatar, created_at FROM users WHERE id=?", (user_id,)).fetchone()
    if not user:
        return jsonify({'error': '用户不存在'}), 404
    return jsonify({
        'id': user['id'],
        'name': user['name'],
        'email': user['email'],
        'role': user['role'],
        'avatar': user['avatar'],
        'created_at': user['created_at']
    })

# ========== 投诉系统（SQLite） ==========

def mask_sensitive(text):
    """脱敏处理：只显示前3位和后4位，中间用***替代"""
    if not text or len(text) <= 7:
        return text
    return text[:3] + '***' + text[-4:]

@app.route('/api/complaints', methods=['GET'])
def get_complaints():
    """获取投诉列表"""
    user_id = request.args.get('user_id', '')
    db = get_db()
    if user_id:
        rows = db.execute("SELECT * FROM complaints WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
    else:
        rows = db.execute("SELECT * FROM complaints ORDER BY created_at DESC LIMIT 100").fetchall()
    complaints = [dict(r) for r in rows]
    return jsonify({'complaints': complaints, 'total': len(complaints)})

@rate_limit(max_requests=15, window_seconds=60)
@app.route('/api/complaint', methods=['POST'])
def submit_complaint():
    """提交投诉"""
    data = request.json or {}
    required_fields = ['type', 'description']
    for field in required_fields:
        if not data.get(field):
            return jsonify({'error': f'缺少必填字段: {field}'}), 400

    # 自动填充可选字段
    contact = data.get('contact', '')
    db = get_db()
    if not contact and data.get('user_id'):
        user = db.execute("SELECT email FROM users WHERE id=?", (data['user_id'],)).fetchone()
        if user:
            contact = user[0]
    complaint_id = 'comp_' + str(uuid.uuid4())[:8]
    db.execute("""INSERT INTO complaints (id, user_id, user_name, type, listing_id, listing_name, description, contact, status)
                  VALUES (?,?,?,?,?,?,?,?,?)""",
               (complaint_id, data.get('user_id', ''), data.get('user_name', '匿名用户'),
                data.get('type'), data.get('listing_id', ''), data.get('listing_name', ''),
                data.get('description'), data.get('contact'), 'pending'))
    db.commit()

    return jsonify({
        'success': True,
        'message': '投诉已提交，我们将在24小时内处理',
        'complaint_id': complaint_id
    })

# ========== 通讯系统（SQLite） ==========

@app.route('/api/conversations', methods=['GET'])
def get_conversations():
    """获取用户的会话列表"""
    user_id = request.args.get('user_id', '')
    if not user_id:
        return jsonify({'error': '缺少user_id'}), 400
    db = get_db()
    # 获取所有涉及该用户的会话
    rows = db.execute("""
        SELECT conversation_id, listing_id, listing_name,
               MAX(id) as last_msg_id
        FROM messages
        WHERE sender_id = ? OR receiver_id = ?
        GROUP BY conversation_id
        ORDER BY last_msg_id DESC
    """, (user_id, user_id)).fetchall()
    conversations = []
    for r in rows:
        conv_id = r['conversation_id']
        # 获取最后一条消息
        last = db.execute("SELECT * FROM messages WHERE id=?", (r['last_msg_id'],)).fetchone()
        if not last:
            continue
        # 未读数
        unread = db.execute("SELECT COUNT(*) FROM messages WHERE conversation_id=? AND receiver_id=? AND is_read=0",
                           (conv_id, user_id)).fetchone()[0]
        conv = {
            'conversation_id': conv_id,
            'sender_id': last['sender_id'],
            'sender_name': last['sender_name'],
            'receiver_id': last['receiver_id'],
            'receiver_name': last['receiver_name'],
            'listing_id': last['listing_id'] or '',
            'listing_name': last['listing_name'] or '',
            'last_message': last['content'],
            'last_time': last['created_at'],
            'unread_count': unread
        }
        conversations.append(conv)
    return jsonify({'conversations': conversations, 'total': len(conversations)})

@app.route('/api/messages/<conversation_id>', methods=['GET'])
def get_messages(conversation_id):
    """获取某个会话的消息记录"""
    user_id = request.args.get('user_id', '')
    db = get_db()
    # 标记为已读
    if user_id:
        db.execute("UPDATE messages SET is_read=1 WHERE conversation_id=? AND receiver_id=? AND is_read=0",
                   (conversation_id, user_id))
        db.commit()
    rows = db.execute("SELECT * FROM messages WHERE conversation_id=? ORDER BY created_at ASC",
                      (conversation_id,)).fetchall()
    messages = [dict(r) for r in rows]
    return jsonify({'messages': messages, 'total': len(messages)})

@rate_limit(max_requests=15, window_seconds=60)
@app.route('/api/message/send', methods=['POST'])
def send_message():
    """发送消息"""
    data = request.json or {}
    required = ['sender_id', 'content']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'缺少必填字段: {field}'}), 400

    # 兼容旧版：自动填充缺失字段
    db = get_db()
    if not data.get('sender_name'):
        sender = db.execute("SELECT name FROM users WHERE id=?", (data['sender_id'],)).fetchone()
        data['sender_name'] = sender['name'] if sender else '用户'
    if not data.get('receiver_id'):
        data['receiver_id'] = 'staff_001'
    if not data.get('receiver_name'):
        receiver = db.execute("SELECT name FROM users WHERE id=?", (data['receiver_id'],)).fetchone()
        data['receiver_name'] = receiver['name'] if receiver else '客服'
    # 生成会话ID（按两人ID排序保证唯一）
    ids = sorted([data['sender_id'], data['receiver_id']])
    conversation_id = f"conv_{ids[0]}_{ids[1]}"
    # 如果关联房源，加到会话ID中区分不同房源的对话
    listing_id = data.get('listing_id', '')
    if listing_id:
        conversation_id = f"{conversation_id}_L{listing_id}"

    db.execute("""INSERT INTO messages (conversation_id, sender_id, sender_name, receiver_id, receiver_name,
                  listing_id, listing_name, content)
                  VALUES (?,?,?,?,?,?,?,?)""",
               (conversation_id, data['sender_id'], data['sender_name'],
                data['receiver_id'], data['receiver_name'],
                listing_id, data.get('listing_name', ''), data['content']))
    db.commit()

    return jsonify({
        'success': True,
        'conversation_id': conversation_id,
        'message': '消息发送成功'
    })

@app.route('/api/message/unread_count', methods=['GET'])
def get_unread_count():
    """获取未读消息数"""
    user_id = request.args.get('user_id', '')
    if not user_id:
        return jsonify({'unread': 0})
    db = get_db()
    count = db.execute("SELECT COUNT(*) FROM messages WHERE receiver_id=? AND is_read=0", (user_id,)).fetchone()[0]
    return jsonify({'unread': count})

# ========== 支付系统（SQLite 模拟支付） ==========

POINT_RATE = 0.01  # 1积分 = $0.01

def _get_or_init_points(db, user_id):
    row = db.execute("SELECT * FROM user_points WHERE user_id=?", (user_id,)).fetchone()
    if row is None:
        db.execute("INSERT INTO user_points (user_id, balance, total_earned) VALUES (?,?,?)", (user_id, 0, 0))
        db.commit()
        return {'balance': 0, 'total_earned': 0, 'total_spent': 0}
    return dict(row)

def _calc_coupon_discount(coupon_row, base_amount):
    if base_amount < float(coupon_row['min_amount']):
        return 0.0
    if coupon_row['type'] == 'amount':
        return min(float(coupon_row['value']), base_amount)
    if coupon_row['type'] == 'percent':
        cap = 80.0  # 百分比券封顶
        return min(round(base_amount * float(coupon_row['value']) / 100, 2), cap)
    return 0.0

@rate_limit(max_requests=10, window_seconds=60)
@app.route('/api/payment/create', methods=['POST'])
def create_payment():
    """创建支付订单（支持积分抵扣、优惠券）"""
    data = request.json or {}
    required = ['user_id', 'user_name', 'listing_id', 'listing_name', 'amount']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'缺少必填字段: {field}'}), 400

    db = get_db()
    user_id = data['user_id']
    original_amount = float(data['amount'])

    # 积分抵扣
    points_used = max(0, int(data.get('points_used', 0)))
    points_discount = 0.0
    if points_used > 0:
        pts = _get_or_init_points(db, user_id)
        if points_used > pts['balance']:
            return jsonify({'error': f'积分不足，当前余额{pts["balance"]}'}), 400
        # 积分抵扣最多覆盖订单30%
        max_discount = round(original_amount * 0.3, 2)
        points_discount = min(round(points_used * POINT_RATE, 2), max_discount)

    # 优惠券
    coupon_id = data.get('coupon_id', '')
    coupon_discount = 0.0
    coupon = None
    if coupon_id:
        coupon = db.execute("SELECT * FROM user_coupons WHERE id=? AND user_id=? AND status='unused'",
                            (coupon_id, user_id)).fetchone()
        if not coupon:
            return jsonify({'error': '优惠券不可用'}), 400
        if coupon['expire_at'] and coupon['expire_at'] < datetime.now().strftime('%Y-%m-%d %H:%M:%S'):
            return jsonify({'error': '优惠券已过期'}), 400
        coupon_discount = _calc_coupon_discount(coupon, original_amount - points_discount)

    final_amount = max(0.01, round(original_amount - points_discount - coupon_discount, 2))

    payment_id = 'PAY' + datetime.now().strftime('%Y%m%d%H%M%S') + str(uuid.uuid4())[:4].upper()
    transaction_no = 'TXN' + datetime.now().strftime('%Y%m%d%H%M%S') + str(uuid.uuid4())[:6].upper()

    db.execute("""INSERT INTO payments (id, user_id, user_name, listing_id, listing_name,
                  amount, original_amount, points_used, points_discount,
                  coupon_id, coupon_discount,
                  nights, check_in, check_out, guests, transaction_no)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (payment_id, user_id, data['user_name'],
                data['listing_id'], data['listing_name'],
                final_amount, original_amount, points_used, points_discount,
                coupon_id, coupon_discount,
                int(data.get('nights', 1)),
                data.get('check_in', ''), data.get('check_out', ''),
                int(data.get('guests', 1)), transaction_no))
    db.commit()

    return jsonify({
        'success': True,
        'payment_id': payment_id,
        'transaction_no': transaction_no,
        'original_amount': original_amount,
        'points_discount': points_discount,
        'coupon_discount': coupon_discount,
        'amount': final_amount,
        'message': '订单已创建，请选择支付方式'
    })

@rate_limit(max_requests=10, window_seconds=60)
@app.route('/api/payment/confirm', methods=['POST'])
def confirm_payment():
    """确认支付（模拟）"""
    data = request.json or {}
    payment_id = data.get('payment_id', '')
    pay_method = data.get('pay_method', 'alipay')

    if not payment_id:
        return jsonify({'error': '缺少payment_id'}), 400

    db = get_db()
    payment = db.execute("SELECT * FROM payments WHERE id=? AND status='pending'", (payment_id,)).fetchone()
    if not payment:
        return jsonify({'error': '订单不存在或已支付'}), 404

    # 模拟支付处理（随机延迟效果）
    import random
    success = random.random() > 0.02  # 98%成功率

    if success:
        db.execute("""UPDATE payments SET status='paid', pay_method=?, paid_at=datetime('now','localtime')
                      WHERE id=?""", (pay_method, payment_id))

        user_id = payment['user_id']
        # 扣减积分
        points_used = int(payment['points_used'] or 0)
        if points_used > 0:
            pts = _get_or_init_points(db, user_id)
            new_balance = pts['balance'] - points_used
            db.execute("""UPDATE user_points SET balance=?, total_spent=total_spent+?, updated_at=datetime('now','localtime')
                          WHERE user_id=?""", (new_balance, points_used, user_id))
            db.execute("INSERT INTO point_logs (user_id, change, reason, ref_id, balance_after) VALUES (?,?,?,?,?)",
                       (user_id, -points_used, '订单抵扣', payment_id, new_balance))

        # 标记优惠券已使用
        if payment['coupon_id']:
            db.execute("""UPDATE user_coupons SET status='used', used_payment_id=?, used_at=datetime('now','localtime')
                          WHERE id=?""", (payment_id, payment['coupon_id']))

        # 发放积分（按实付金额，每$1得10积分）
        earned = int(float(payment['amount']) * 10)
        if earned > 0:
            pts = _get_or_init_points(db, user_id)
            new_balance = pts['balance'] + earned
            db.execute("""UPDATE user_points SET balance=?, total_earned=total_earned+?, updated_at=datetime('now','localtime')
                          WHERE user_id=?""", (new_balance, earned, user_id))
            db.execute("INSERT INTO point_logs (user_id, change, reason, ref_id, balance_after) VALUES (?,?,?,?,?)",
                       (user_id, earned, '消费返积分', payment_id, new_balance))

        db.commit()
        return jsonify({
            'success': True,
            'payment_id': payment_id,
            'transaction_no': payment['transaction_no'],
            'amount': payment['amount'],
            'pay_method': pay_method,
            'paid_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'points_earned': earned,
            'message': '支付成功'
        })
    else:
        return jsonify({'error': '支付失败，请重试', 'success': False}), 400

@app.route('/api/payment/cancel', methods=['POST'])
def cancel_payment():
    """取消未支付订单"""
    data = request.json or {}
    payment_id = data.get('payment_id', '')
    if not payment_id:
        return jsonify({'error': '缺少payment_id'}), 400
    db = get_db()
    db.execute("UPDATE payments SET status='cancelled' WHERE id=? AND status='pending'", (payment_id,))
    db.commit()
    return jsonify({'success': True, 'message': '订单已取消'})

# ========== 退款 ==========

@rate_limit(max_requests=5, window_seconds=60)
@app.route('/api/refund/apply', methods=['POST'])
def refund_apply():
    """申请退款（已支付订单）"""
    data = request.json or {}
    payment_id = data.get('payment_id', '')
    reason = data.get('reason', '').strip()
    if not payment_id:
        return jsonify({'error': '缺少payment_id'}), 400
    if not reason:
        return jsonify({'error': '请填写退款原因'}), 400

    db = get_db()
    payment = db.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
    if not payment:
        return jsonify({'error': '订单不存在'}), 404
    if payment['status'] != 'paid':
        return jsonify({'error': '只有已支付订单可申请退款'}), 400

    existing = db.execute("SELECT id FROM refunds WHERE payment_id=? AND status IN ('processing','completed')",
                          (payment_id,)).fetchone()
    if existing:
        return jsonify({'error': '该订单已申请过退款'}), 400

    refund_id = 'RFD' + datetime.now().strftime('%Y%m%d%H%M%S') + str(uuid.uuid4())[:4].upper()
    refund_no = 'RTN' + datetime.now().strftime('%Y%m%d%H%M%S') + str(uuid.uuid4())[:6].upper()

    db.execute("""INSERT INTO refunds (id, payment_id, user_id, amount, reason, status, refund_no)
                  VALUES (?,?,?,?,?,?,?)""",
               (refund_id, payment_id, payment['user_id'], float(payment['amount']),
                reason, 'processing', refund_no))
    db.execute("UPDATE payments SET status='refunding' WHERE id=?", (payment_id,))
    db.commit()

    return jsonify({
        'success': True,
        'refund_id': refund_id,
        'refund_no': refund_no,
        'amount': float(payment['amount']),
        'message': '退款申请已提交，预计1-3秒到账'
    })

@rate_limit(max_requests=5, window_seconds=60)
@app.route('/api/refund/process', methods=['POST'])
def refund_process():
    """模拟退款到账（前端定时器触发）"""
    data = request.json or {}
    refund_id = data.get('refund_id', '')
    if not refund_id:
        return jsonify({'error': '缺少refund_id'}), 400
    db = get_db()
    refund = db.execute("SELECT * FROM refunds WHERE id=? AND status='processing'", (refund_id,)).fetchone()
    if not refund:
        return jsonify({'error': '退款单不存在或已处理'}), 404

    db.execute("UPDATE refunds SET status='completed', completed_at=datetime('now','localtime') WHERE id=?", (refund_id,))
    db.execute("UPDATE payments SET status='refunded' WHERE id=?", (refund['payment_id'],))

    payment = db.execute("SELECT * FROM payments WHERE id=?", (refund['payment_id'],)).fetchone()
    user_id = payment['user_id']

    # 退还积分
    points_used = int(payment['points_used'] or 0)
    if points_used > 0:
        pts = _get_or_init_points(db, user_id)
        new_balance = pts['balance'] + points_used
        db.execute("""UPDATE user_points SET balance=?, total_spent=total_spent-?, updated_at=datetime('now','localtime')
                      WHERE user_id=?""", (new_balance, points_used, user_id))
        db.execute("INSERT INTO point_logs (user_id, change, reason, ref_id, balance_after) VALUES (?,?,?,?,?)",
                   (user_id, points_used, '退款返还积分', payment['id'], new_balance))

    # 退还优惠券
    if payment['coupon_id']:
        db.execute("UPDATE user_coupons SET status='unused', used_payment_id='', used_at='' WHERE id=?",
                   (payment['coupon_id'],))

    # 扣回消费返的积分
    earned = int(float(payment['amount']) * 10)
    if earned > 0:
        pts = _get_or_init_points(db, user_id)
        new_balance = max(0, pts['balance'] - earned)
        db.execute("""UPDATE user_points SET balance=?, total_earned=total_earned-?, updated_at=datetime('now','localtime')
                      WHERE user_id=?""", (new_balance, earned, user_id))
        db.execute("INSERT INTO point_logs (user_id, change, reason, ref_id, balance_after) VALUES (?,?,?,?,?)",
                   (user_id, -earned, '退款扣回积分', payment['id'], new_balance))

    db.commit()
    return jsonify({'success': True, 'message': '退款已到账'})

@app.route('/api/refunds', methods=['GET'])
def list_refunds():
    user_id = request.args.get('user_id', '')
    if not user_id:
        return jsonify({'error': '缺少user_id'}), 400
    db = get_db()
    rows = db.execute("SELECT * FROM refunds WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
    return jsonify({'refunds': [dict(r) for r in rows], 'total': len(rows)})

# ========== 积分 ==========

@app.route('/api/points/<user_id>', methods=['GET'])
def get_user_points(user_id):
    db = get_db()
    pts = _get_or_init_points(db, user_id)
    db = get_db()
    logs = db.execute("SELECT * FROM point_logs WHERE user_id=? ORDER BY id DESC LIMIT 30", (user_id,)).fetchall()
    return jsonify({
        'balance': pts['balance'],
        'total_earned': pts['total_earned'],
        'total_spent': pts['total_spent'],
        'logs': [dict(r) for r in logs]
    })

# ========== 优惠券 ==========

@app.route('/api/coupons/templates', methods=['GET'])
def list_coupon_templates():
    db = get_db()
    rows = db.execute("SELECT * FROM coupon_templates WHERE active=1").fetchall()
    return jsonify({'templates': [dict(r) for r in rows]})

@app.route('/api/coupons/claim', methods=['POST'])
def claim_coupon():
    """用户领取优惠券"""
    data = request.json or {}
    user_id = data.get('user_id', '')
    template_id = data.get('template_id', '')
    if not user_id or not template_id:
        return jsonify({'error': '缺少参数'}), 400
    db = get_db()
    tpl = db.execute("SELECT * FROM coupon_templates WHERE id=? AND active=1", (template_id,)).fetchone()
    if not tpl:
        return jsonify({'error': '优惠券模板不存在'}), 404
    # 限领一张
    existing = db.execute("SELECT id FROM user_coupons WHERE user_id=? AND template_id=? AND status='unused'",
                          (user_id, template_id)).fetchone()
    if existing:
        return jsonify({'error': '您已领取过该优惠券'}), 400

    coupon_id = 'cup_' + str(uuid.uuid4())[:10]
    from datetime import timedelta
    expire_at = (datetime.now() + timedelta(days=int(tpl['valid_days']))).strftime('%Y-%m-%d %H:%M:%S')
    db.execute("""INSERT INTO user_coupons (id, user_id, template_id, title, type, value, min_amount,
                  description, expire_at) VALUES (?,?,?,?,?,?,?,?,?)""",
               (coupon_id, user_id, template_id, tpl['title'], tpl['type'], tpl['value'],
                tpl['min_amount'], tpl['description'], expire_at))
    db.commit()
    return jsonify({'success': True, 'coupon_id': coupon_id, 'message': '领取成功'})

@app.route('/api/coupons/<user_id>', methods=['GET'])
def list_user_coupons(user_id):
    """用户优惠券列表"""
    status = request.args.get('status', '')
    min_amount = float(request.args.get('min_amount', 0))
    db = get_db()
    if status:
        rows = db.execute("SELECT * FROM user_coupons WHERE user_id=? AND status=? ORDER BY created_at DESC",
                          (user_id, status)).fetchall()
    else:
        rows = db.execute("SELECT * FROM user_coupons WHERE user_id=? ORDER BY created_at DESC",
                          (user_id,)).fetchall()
    coupons = []
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    for r in rows:
        d = dict(r)
        d['expired'] = bool(d['expire_at'] and d['expire_at'] < now_str)
        d['eligible'] = (d['status'] == 'unused' and not d['expired']
                         and (min_amount == 0 or float(d['min_amount']) <= min_amount))
        coupons.append(d)
    return jsonify({'coupons': coupons, 'total': len(coupons)})

@app.route('/api/payments', methods=['GET'])
def get_payments():
    """获取支付记录"""
    user_id = request.args.get('user_id', '')
    status = request.args.get('status', '')
    if not user_id:
        return jsonify({'error': '缺少user_id'}), 400
    db = get_db()
    if status:
        rows = db.execute("SELECT * FROM payments WHERE user_id=? AND status=? ORDER BY created_at DESC", (user_id, status)).fetchall()
    else:
        rows = db.execute("SELECT * FROM payments WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
    payments = [dict(r) for r in rows]
    return jsonify({'payments': payments, 'total': len(payments)})

@app.route('/api/payment/<payment_id>')
def get_payment(payment_id):
    """获取支付详情"""
    db = get_db()
    payment = db.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
    if not payment:
        return jsonify({'error': '订单不存在'}), 404
    return jsonify(dict(payment))

# ========== VIP 与客服系统 ==========

@app.route('/api/vip/status', methods=['GET'])
def vip_status():
    """查询VIP状态"""
    user_id = request.args.get('user_id', '')
    if not user_id:
        return jsonify({'error': '缺少user_id'}), 400
    db = get_db()
    vip = db.execute("SELECT * FROM vip_members WHERE user_id=?", (user_id,)).fetchone()
    if vip:
        # 检查是否过期
        if vip['expire_date'] and vip['expire_date'] < datetime.now().strftime('%Y-%m-%d'):
            db.execute("UPDATE vip_members SET vip_level='expired' WHERE user_id=?", (user_id,))
            db.commit()
            return jsonify({'is_vip': False, 'vip': dict(vip), 'message': 'VIP已过期'})
        return jsonify({'is_vip': True, 'vip': dict(vip)})
    return jsonify({'is_vip': False, 'vip': None})

@app.route('/api/vip/activate', methods=['POST'])
def vip_activate():
    """开通VIP"""
    data = request.json or {}
    user_id = data.get('user_id', '')
    user_name = data.get('user_name', '')
    vip_type = data.get('vip_type', 'monthly')  # monthly/yearly
    if not user_id:
        return jsonify({'error': '缺少user_id'}), 400
    db = get_db()
    existing = db.execute("SELECT * FROM vip_members WHERE user_id=?", (user_id,)).fetchone()
    now = datetime.now()
    if vip_type == 'yearly':
        months = 12
        level = 'vip_yearly'
    else:
        months = 1
        level = 'vip_monthly'
    start = now.strftime('%Y-%m-%d')
    from dateutil.relativedelta import relativedelta
    expire = (now + relativedelta(months=months)).strftime('%Y-%m-%d') if 'relativedelta' in dir() else start
    # 简单计算过期日
    try:
        from datetime import timedelta
        if vip_type == 'yearly':
            expire = (now.replace(year=now.year+1)).strftime('%Y-%m-%d')
        else:
            if now.month == 12:
                expire = now.replace(year=now.year+1, month=1).strftime('%Y-%m-%d')
            else:
                expire = now.replace(month=now.month+1).strftime('%Y-%m-%d')
    except (ValueError, TypeError):
        expire = start
    if existing:
        db.execute("UPDATE vip_members SET vip_level=?, vip_type=?, start_date=?, expire_date=? WHERE user_id=?",
                   (level, vip_type, start, expire, user_id))
    else:
        db.execute("INSERT INTO vip_members (id, user_id, user_name, vip_level, vip_type, start_date, expire_date) VALUES (?,?,?,?,?,?,?)",
                   ('vip_' + uuid.uuid4().hex[:8], user_id, user_name, level, vip_type, start, expire))
    db.commit()
    return jsonify({'success': True, 'message': f'VIP已开通（{vip_type}）', 'expire_date': expire, 'vip_level': level})

@app.route('/api/vip/services', methods=['GET'])
def vip_services():
    """获取VIP服务列表"""
    db = get_db()
    rows = db.execute("SELECT * FROM vip_services ORDER BY sort_order").fetchall()
    return jsonify({'services': [dict(r) for r in rows]})

@app.route('/api/vip/service/order', methods=['POST'])
def vip_service_order():
    """预约VIP服务（需经理审批）"""
    data = request.json or {}
    user_id = data.get('user_id', '')
    user_name = data.get('user_name', '')
    service_name = data.get('service_name', '')
    service_type = data.get('service_type', '')
    contact = data.get('contact', '')
    detail = data.get('detail', '')
    if not user_id or not service_name:
        return jsonify({'error': '缺少必填字段'}), 400
    db = get_db()
    order_id = 'VS' + datetime.now().strftime('%Y%m%d%H%M%S') + uuid.uuid4().hex[:4].upper()
    # VIP用户自动分配专属客服
    assigned_staff = ''
    vip = db.execute("SELECT * FROM vip_members WHERE user_id=? AND vip_level IN ('vip_monthly','vip_yearly')", (user_id,)).fetchone()
    if vip:
        staff = db.execute("SELECT id, name FROM users WHERE id='staff_001'").fetchone()
        if staff:
            assigned_staff = staff['name'] + '（专属客服）'
    db.execute("""INSERT INTO vip_service_orders (id, user_id, user_name, service_name, service_type, contact, detail, status)
                  VALUES (?,?,?,?,?,?,?,?)""", (order_id, user_id, user_name, service_name, service_type, contact, detail, 'pending_approval'))
    db.commit()
    # 自动通知专属客服（通过客服消息系统）
    if assigned_staff:
        conv_id = 'sup_vip_' + user_id
        db.execute("""INSERT INTO support_messages (conversation_id, sender_id, sender_name, sender_role,
                      receiver_id, receiver_name, content)
                      VALUES (?,?,?,?,?,?,?)""",
                   (conv_id, 'system', '系统通知', 'system', 'staff_001', assigned_staff,
                    f'[VIP服务预约] {user_name} 预约了"{service_name}"，订单号: {order_id}。详情: {detail}。联系方式: {contact}。请尽快审批。'))
        db.commit()
    return jsonify({'success': True, 'order_id': order_id, 'message': f'{service_name}预约已提交，等待经理审批', 'assigned_staff': assigned_staff})

@app.route('/api/vip/service/approve', methods=['POST'])
def vip_service_approve():
    """经理审批VIP服务预约"""
    data = request.json or {}
    order_id = data.get('order_id', '')
    action = data.get('action', '')  # approve / reject
    staff_name = data.get('staff_name', '经理')
    note = data.get('note', '')
    if not order_id or action not in ('approve', 'reject'):
        return jsonify({'error': '参数错误'}), 400
    db = get_db()
    order = db.execute("SELECT * FROM vip_service_orders WHERE id=?", (order_id,)).fetchone()
    if not order:
        return jsonify({'error': '订单不存在'}), 404
    new_status = 'approved' if action == 'approve' else 'rejected'
    db.execute("UPDATE vip_service_orders SET status=?, updated_at=datetime('now','localtime') WHERE id=?", (new_status, order_id))
    db.commit()
    # 通知用户
    conv_id = 'sup_vip_' + order['user_id']
    msg = f'[审批结果] 您的"{order["service_name"]}"预约已{("通过 ✓" if action=="approve" else "被拒绝 ✗")}。{note}'
    db.execute("""INSERT INTO support_messages (conversation_id, sender_id, sender_name, sender_role,
                  receiver_id, receiver_name, content)
                  VALUES (?,?,?,?,?,?,?)""",
               (conv_id, 'staff_001', staff_name, 'staff', order['user_id'], order['user_name'], msg))
    db.commit()
    return jsonify({'success': True, 'message': f'订单已{("审批通过" if action=="approve" else "拒绝")}'})

@app.route('/api/vip/service/orders', methods=['GET'])
def vip_service_orders():
    """获取VIP服务订单"""
    user_id = request.args.get('user_id', '')
    if not user_id:
        return jsonify({'error': '缺少user_id'}), 400
    db = get_db()
    rows = db.execute("SELECT * FROM vip_service_orders WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
    return jsonify({'orders': [dict(r) for r in rows]})

# ========== 平台客服系统 ==========

@app.route('/api/support/conversations', methods=['GET'])
def support_conversations():
    """获取客服会话列表"""
    user_id = request.args.get('user_id', '')
    role = request.args.get('role', '')
    if not user_id:
        return jsonify({'error': '缺少user_id'}), 400
    db = get_db()
    if role == 'staff':
        # 客服看到所有包含用户消息的会话
        rows = db.execute("""SELECT sm.conversation_id, sm.sender_id, sm.sender_name, sm.sender_role, sm.receiver_id, sm.receiver_name,
                            sm.content AS last_msg, sm.created_at AS last_time,
                            (SELECT COUNT(*) FROM support_messages sm2 WHERE sm2.conversation_id = sm.conversation_id
                             AND sm2.sender_role = 'user' AND sm2.is_read = 0) AS unread
                            FROM support_messages sm
                            INNER JOIN (SELECT conversation_id, MAX(id) AS max_id FROM support_messages GROUP BY conversation_id) latest
                            ON sm.id = latest.max_id
                            WHERE sm.conversation_id IN (SELECT DISTINCT conversation_id FROM support_messages WHERE sender_role='user')
                            ORDER BY sm.created_at DESC""").fetchall()
    else:
        # 用户只看到自己的会话
        rows = db.execute("""SELECT sm.conversation_id, sm.sender_id, sm.sender_name, sm.sender_role, sm.receiver_id, sm.receiver_name,
                            sm.content AS last_msg, sm.created_at AS last_time,
                            (SELECT COUNT(*) FROM support_messages sm2 WHERE sm2.conversation_id = sm.conversation_id
                             AND sm2.sender_role = 'staff' AND sm2.is_read = 0) AS unread
                            FROM support_messages sm
                            INNER JOIN (SELECT conversation_id, MAX(id) AS max_id FROM support_messages
                             WHERE sender_id = ? OR receiver_id = ? GROUP BY conversation_id) latest
                            ON sm.id = latest.max_id ORDER BY sm.created_at DESC""", (user_id, user_id)).fetchall()
    return jsonify({'conversations': [dict(r) for r in rows]})

@app.route('/api/support/messages/<conversation_id>', methods=['GET'])
def support_messages(conversation_id):
    user_id = request.args.get('user_id', '')
    role = request.args.get('role', '')
    db = get_db()
    # 标记已读：用户标记staff发的消息，staff标记user发的消息
    if role == 'staff':
        db.execute("UPDATE support_messages SET is_read=1 WHERE conversation_id=? AND sender_role='user' AND is_read=0",
                   (conversation_id,))
    elif user_id:
        db.execute("UPDATE support_messages SET is_read=1 WHERE conversation_id=? AND sender_role='staff' AND is_read=0",
                   (conversation_id,))
    db.commit()
    rows = db.execute("SELECT * FROM support_messages WHERE conversation_id=? ORDER BY created_at ASC", (conversation_id,)).fetchall()
    return jsonify({'messages': [dict(r) for r in rows]})

@app.route('/api/support/send', methods=['POST'])
def support_send():
    """发送客服消息"""
    data = request.json or {}
    required = ['sender_id', 'sender_name', 'sender_role', 'content']
    for f in required:
        if not data.get(f):
            return jsonify({'error': f'缺少: {f}'}), 400
    db = get_db()
    conv_id = data.get('conversation_id', '')
    if not conv_id:
        conv_id = 'sup_' + uuid.uuid4().hex[:12]

    sender_role = data['sender_role']
    receiver_id = data.get('receiver_id', '')
    receiver_name = data.get('receiver_name', '')

    # 根据发送者角色确定接收者
    if sender_role == 'user':
        # 用户发给客服：VIP分配专属客服，普通用户分配平台客服
        vip = db.execute("SELECT * FROM vip_members WHERE user_id=? AND vip_level IN ('vip_monthly','vip_yearly')", (data['sender_id'],)).fetchone()
        if vip:
            staff = db.execute("SELECT id, name FROM users WHERE id='staff_001'").fetchone()
            if staff:
                receiver_id = staff['id']
                receiver_name = staff['name'] + '（专属客服）'
        if not receiver_id:
            receiver_id = 'staff_001'
            receiver_name = '平台客服'
    elif sender_role == 'staff':
        # 客服回复用户：从会话历史中找到用户ID
        if not receiver_id and conv_id:
            msg = db.execute("SELECT sender_id, sender_name FROM support_messages WHERE conversation_id=? AND sender_role='user' ORDER BY id ASC LIMIT 1", (conv_id,)).fetchone()
            if msg:
                receiver_id = msg['sender_id']
                receiver_name = msg['sender_name']
        if not receiver_id:
            receiver_id = 'user_unknown'
            receiver_name = '用户'

    db.execute("""INSERT INTO support_messages (conversation_id, sender_id, sender_name, sender_role,
                  receiver_id, receiver_name, content)
                  VALUES (?,?,?,?,?,?,?)""",
               (conv_id, data['sender_id'], data['sender_name'], sender_role,
                receiver_id, receiver_name, data['content']))
    db.commit()
    return jsonify({'success': True, 'conversation_id': conv_id, 'receiver_name': receiver_name})

@app.route('/api/support/unread', methods=['GET'])
def support_unread():
    user_id = request.args.get('user_id', '')
    if not user_id:
        return jsonify({'unread': 0})
    db = get_db()
    count = db.execute("SELECT COUNT(*) FROM support_messages WHERE receiver_id=? AND is_read=0", (user_id,)).fetchone()[0]
    return jsonify({'unread': count})

# ========== 房东认证系统 ==========

@app.route('/api/host/apply', methods=['POST'])
def host_apply():
    """申请成为房东"""
    data = request.json or {}
    required = ['user_id', 'user_name', 'id_card', 'property_license']
    for f in required:
        if not data.get(f):
            return jsonify({'error': f'请填写{f}'}), 400
    db = get_db()
    existing = db.execute("SELECT * FROM host_applications WHERE user_id=?", (data['user_id'],)).fetchone()
    if existing:
        return jsonify({'error': '您已提交申请，请等待审核'}), 400
    app_id = 'HA' + uuid.uuid4().hex[:10].upper()
    db.execute("""INSERT INTO host_applications (id, user_id, user_name, id_card, property_license,
                  property_address, property_desc)
                  VALUES (?,?,?,?,?,?,?)""",
               (app_id, data['user_id'], data['user_name'], data['id_card'], data['property_license'],
                data.get('property_address', ''), data.get('property_desc', '')))
    db.commit()
    return jsonify({'success': True, 'app_id': app_id, 'message': '房东认证申请已提交，等待平台审核'})

@app.route('/api/host/status', methods=['GET'])
def host_status():
    """查询房东认证状态"""
    user_id = request.args.get('user_id', '')
    if not user_id:
        return jsonify({'error': '缺少user_id'}), 400
    db = get_db()
    app = db.execute("SELECT * FROM host_applications WHERE user_id=?", (user_id,)).fetchone()
    if app:
        return jsonify({'applied': True, 'application': dict(app)})
    return jsonify({'applied': False})

@app.route('/api/host/applications', methods=['GET'])
def host_applications_list():
    """获取所有房东认证申请（工作人员用）"""
    db = get_db()
    rows = db.execute("SELECT * FROM host_applications ORDER BY created_at DESC").fetchall()
    applications = []
    for r in rows:
        app_dict = dict(r)
        app_dict['id_card'] = mask_sensitive(app_dict.get('id_card', ''))
        app_dict['property_license'] = mask_sensitive(app_dict.get('property_license', ''))
        applications.append(app_dict)
    return jsonify({'applications': applications})

@app.route('/api/host/review/<app_id>', methods=['PUT'])
def host_review(app_id):
    """审核房东认证"""
    data = request.json or {}
    action = data.get('action', '')  # approve / reject
    note = data.get('note', '')
    reviewer = data.get('reviewer', '管理员')
    if action not in ('approve', 'reject'):
        return jsonify({'error': '无效操作'}), 400
    db = get_db()
    app = db.execute("SELECT * FROM host_applications WHERE id=?", (app_id,)).fetchone()
    if not app:
        return jsonify({'error': '申请不存在'}), 404
    new_status = 'approved' if action == 'approve' else 'rejected'
    db.execute("UPDATE host_applications SET status=?, review_note=?, reviewed_by=?, reviewed_at=datetime('now','localtime') WHERE id=?",
               (new_status, note, reviewer, app_id))
    if action == 'approve':
        db.execute("UPDATE users SET role='host' WHERE id=?", (app['user_id'],))
    db.commit()
    return jsonify({'success': True, 'message': f'申请已{("通过" if action=="approve" else "拒绝")}'})

# ========== 增强定价系统 ==========

@app.route('/api/predict/enhanced', methods=['POST'])
def predict_enhanced():
    """增强定价：平台估价+建议+星级推荐"""
    data = request.json or {}
    # 直接用请求参数计算，不依赖 predict_price 函数
    bedrooms = float(data.get('bedrooms', 1))
    bathrooms = float(data.get('bathrooms', 1))
    accommodates = float(data.get('accommodates', 2))
    beds = float(data.get('beds', 1))
    amenities = data.get('amenities', [])
    room_type = data.get('room_type', 'Entire home/apt')

    # 简单定价估算
    base = 30 + bedrooms * 25 + bathrooms * 15 + accommodates * 8 + beds * 5
    if room_type == 'Private room':
        base *= 0.55
    elif room_type == 'Shared room':
        base *= 0.35
    base += len(amenities) * 3
    base_price = round(base, 2)

    # 平台估价（±10%）
    platform_price = round(base_price * random.uniform(0.9, 1.1), 2)

    # 星级推荐
    if base_price >= 150:
        star_rating = round(random.uniform(4.5, 5.0), 1)
        level = '豪华'
        badge = '⭐⭐⭐⭐⭐'
        suggestion = '建议定位为高端房源，突出独特设计和优质服务'
    elif base_price >= 80:
        star_rating = round(random.uniform(4.0, 4.8), 1)
        level = '舒适'
        badge = '⭐⭐⭐⭐'
        suggestion = '建议完善设施配置，提升用户评分至4.5以上'
    elif base_price >= 40:
        star_rating = round(random.uniform(3.5, 4.5), 1)
        level = '经济'
        badge = '⭐⭐⭐'
        suggestion = '建议保持性价比优势，可适当增加基础设施'
    else:
        star_rating = round(random.uniform(3.0, 4.0), 1)
        level = '基础'
        badge = '⭐⭐'
        suggestion = '建议检查房源基本条件，适当提升装修水平'

    suggestions = [
        f'当前区域平均房价: ${base_price:.0f}/晚',
        f'平台建议定价: ${platform_price:.0f}/晚',
        f'推荐星级: {badge} ({star_rating}星)',
        f'房源等级: {level}',
        suggestion,
        '建议上传高清房源照片提升预订率',
        '快速响应客户咨询可提升搜索排名'
    ]

    return jsonify({
        'predicted_price': base_price,
        'platform_price': platform_price,
        'star_rating': star_rating,
        'level': level,
        'badge': badge,
        'suggestions': suggestions,
        'market_data': {
            'district_avg': round(base_price * random.uniform(0.85, 1.15), 2),
            'district_min': round(base_price * 0.5, 2),
            'district_max': round(base_price * 2.0, 2),
            'occupancy_rate': round(random.uniform(0.6, 0.95), 2)
        }
    })

# ========== 一键上架 ==========

@app.route('/api/listing/publish', methods=['POST'])
def publish_listing():
    """一键上架房源"""
    data = request.json or {}
    user_id = data.get('user_id', '')
    user_name = data.get('user_name', '')
    name = data.get('name', '')
    price = data.get('price', 0)
    platform_price = data.get('platform_price', 0)
    star_rating = data.get('star_rating', 0)
    district = data.get('district', '')
    room_type = data.get('room_type', '')
    if not user_id or not name:
        return jsonify({'error': '缺少必填字段: user_id, name'}), 400
    # 检查是否已认证房东
    db = get_db()
    app = db.execute("SELECT * FROM host_applications WHERE user_id=? AND status='approved'", (user_id,)).fetchone()
    if not app:
        return jsonify({'error': '请先完成房东认证'}), 403
    listing_id = 'PL' + datetime.now().strftime('%Y%m%d%H%M%S') + uuid.uuid4().hex[:4].upper()
    db.execute("""INSERT INTO listings_published (id, user_id, user_name, name, price, platform_price,
                  star_rating, district, room_type)
                  VALUES (?,?,?,?,?,?,?,?,?)""",
               (listing_id, user_id, user_name, name, float(price), float(platform_price),
                float(star_rating), district, room_type))
    db.commit()
    return jsonify({'success': True, 'listing_id': listing_id, 'message': '房源已成功上架！'})

@app.route('/api/listing/my', methods=['GET'])
def my_listings():
    """获取我的上架房源"""
    user_id = request.args.get('user_id', '')
    if not user_id:
        return jsonify({'error': '缺少user_id'}), 400
    db = get_db()
    rows = db.execute("SELECT * FROM listings_published WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
    return jsonify({'listings': [dict(r) for r in rows]})

# ========== 加盟申请 ==========

@app.route('/api/join-us', methods=['POST'])
def join_us():
    """提交加盟申请"""
    data = request.json or {}
    required = ['name', 'phone', 'email']
    for f in required:
        if not data.get(f):
            return jsonify({'error': f'请填写{f}'}), 400
    db = get_db()
    app_id = 'JOIN' + datetime.now().strftime('%Y%m%d%H%M%S') + uuid.uuid4().hex[:4].upper()
    try:
        db.execute("""INSERT INTO complaints (id, user_id, user_name, type, listing_id, listing_name, description, contact, status)
                      VALUES (?,?,?,?,?,?,?,?,?)""",
                   (app_id, '', data.get('name', ''), '加盟申请', data.get('join_type', ''),
                    data.get('company', ''),
                    f"类型:{data.get('join_type','')} | 城市:{data.get('city','')} | 房源数:{data.get('rooms','')} | 简介:{data.get('description','')}",
                    f"{data.get('phone','')} / {data.get('email','')}",
                    'pending'))
        db.commit()
    except (sqlite3.IntegrityError, sqlite3.OperationalError):
        db.execute("""CREATE TABLE IF NOT EXISTS franchise_applications (
            id TEXT PRIMARY KEY, name TEXT, phone TEXT, email TEXT, company TEXT,
            join_type TEXT, city TEXT, rooms TEXT, description TEXT,
            status TEXT DEFAULT 'pending', created_at TEXT DEFAULT (datetime('now','localtime'))
        )""")
        db.execute("""INSERT INTO franchise_applications (id, name, phone, email, company, join_type, city, rooms, description)
                      VALUES (?,?,?,?,?,?,?,?,?)""",
                   (app_id, data.get('name'), data.get('phone'), data.get('email'),
                    data.get('company'), data.get('join_type'), data.get('city'),
                    data.get('rooms'), data.get('description')))
        db.commit()
    return jsonify({'success': True, 'app_id': app_id, 'message': '加盟申请已提交，我们将在3个工作日内与您联系'})

# ========== 人机验证（数学计算验证码） ==========

_captcha_store = {}

@rate_limit(max_requests=30, window_seconds=60)
@app.route('/api/captcha/generate', methods=['GET'])
def generate_captcha():
    """生成数学计算验证码"""
    captcha_id = 'cap_' + uuid.uuid4().hex[:8]
    ops = ['+', '-', '×']
    op = random.choice(ops)
    if op == '+':
        a, b = random.randint(10, 99), random.randint(10, 99)
        answer = a + b
    elif op == '-':
        a = random.randint(20, 99)
        b = random.randint(1, a)
        answer = a - b
    else:
        a, b = random.randint(2, 12), random.randint(2, 12)
        answer = a * b
    _captcha_store[captcha_id] = {'answer': answer, 'created_at': datetime.now().timestamp()}
    # 清理过期
    now = datetime.now().timestamp()
    for k in [k for k, v in _captcha_store.items() if now - v['created_at'] > 300]:
        del _captcha_store[k]
    return jsonify({'success': True, 'captcha_id': captcha_id, 'question': f'{a} {op} {b} = ?'})

@app.route('/api/captcha/verify', methods=['POST'])
def verify_captcha():
    """验证答案"""
    data = request.json or {}
    captcha_id = data.get('captcha_id', '')
    user_answer = data.get('answer', '')
    if captcha_id not in _captcha_store:
        return jsonify({'success': False, 'error': '验证码已过期，请刷新'})
    captcha = _captcha_store.pop(captcha_id)
    try:
        if int(user_answer) == captcha['answer']:
            return jsonify({'success': True, 'message': '验证通过'})
    except ValueError:
        pass
    return jsonify({'success': False, 'error': '答案错误，请重试'})

# ========== AI 智能助手 ==========

import re

def _ai_extract_price(text):
    """从文本提取价格上限，例如 '100美元以下' '<$200'"""
    m = re.search(r'(\d{2,4})', text)
    return float(m.group(1)) if m else None

def _ai_extract_district(text):
    """从文本匹配区域名"""
    text_lower = text.lower()
    for d in df_listings['neighbourhood_cleansed'].unique():
        if d and (str(d).lower() in text_lower or text_lower in str(d).lower()):
            return d
    keyword_map = {
        '老城': 'Ciutat Vella', '中心': 'Eixample', '海边': 'Sant Martí',
        '高地': 'Sarrià-Sant Gervasi', '哥特': 'Ciutat Vella'
    }
    for k, v in keyword_map.items():
        if k in text:
            return v
    return None

def _ai_extract_room_type(text):
    if any(k in text for k in ['整租', '整套', '独立公寓', 'entire']):
        return 'Entire home/apt'
    if any(k in text for k in ['私人', '单间', '私房', 'private']):
        return 'Private room'
    if any(k in text for k in ['合租', '共享', 'shared']):
        return 'Shared room'
    return None

@app.route('/api/ai/chat', methods=['POST'])
@rate_limit(max_requests=20, window_seconds=60)
def ai_chat():
    """智能助手 - 基于规则+数据的轻量对话"""
    data = request.json or {}
    msg = (data.get('message') or '').strip()
    user_id = data.get('user_id', '')
    if not msg:
        return jsonify({'error': '请输入问题'}), 400

    msg_lower = msg.lower()

    # 1. 推荐意图
    if any(k in msg for k in ['推荐', '介绍', '找', '想要', '帮我看']) or 'recommend' in msg_lower:
        district = _ai_extract_district(msg)
        room_type = _ai_extract_room_type(msg)
        max_price = _ai_extract_price(msg) or 200

        filt = df_listings.copy()
        if district:
            filt = filt[filt['neighbourhood_cleansed'] == district]
        if room_type:
            filt = filt[filt['room_type'] == room_type]
        filt = filt[filt['price_num'] <= max_price]
        filt = filt.sort_values(['review_scores_rating', 'number_of_reviews'], ascending=False).head(3)

        if len(filt) == 0:
            return jsonify({
                'reply': f'抱歉，没有找到满足条件的房源（区域: {district or "全部"}, 房型: {room_type or "全部"}, 价格 ≤ ${max_price}）。要不要放宽预算试试？',
                'type': 'text'
            })

        recs = []
        for _, r in filt.iterrows():
            recs.append({
                'id': int(r['id']),
                'name': str(r.get('name', ''))[:50],
                'price': round(float(r['price_num'])),
                'rating': round(float(r.get('review_scores_rating', 0)), 1),
                'district': str(r.get('neighbourhood_cleansed', '')),
                'image': image_url_map.get(str(r['id']), ''),
            })
        summary = f'为你找到 {len(recs)} 套'
        if district: summary += f'「{district}」'
        if room_type:
            type_map = {'Entire home/apt': '整租', 'Private room': '私人房间', 'Shared room': '合住'}
            summary += type_map.get(room_type, '')
        summary += f'高分房源，价格 ≤ ${int(max_price)}：'
        return jsonify({'reply': summary, 'type': 'recommendations', 'listings': recs})

    # 2. 定价/估价意图
    if any(k in msg for k in ['定价', '估价', '多少钱', '值多少', '建议价', '应该卖']) or 'price' in msg_lower:
        district = _ai_extract_district(msg) or 'Eixample'
        room_type = _ai_extract_room_type(msg) or 'Entire home/apt'
        beds = 2
        m = re.search(r'(\d+)\s*[卧间]', msg)
        if m: beds = int(m.group(1))

        district_data = df_listings[df_listings['neighbourhood_cleansed'] == district]
        similar = district_data[district_data['room_type'] == room_type]
        area_avg = round(float(district_data['price_num'].mean()), 0) if len(district_data) > 0 else 80
        median = round(float(district_data['price_num'].median()), 0) if len(district_data) > 0 else 75
        type_factor = {'Entire home/apt': 1.3, 'Private room': 0.7, 'Shared room': 0.5}.get(room_type, 1.0)
        predicted = max(15, round(median * type_factor + (beds - 1) * 12))
        type_map = {'Entire home/apt': '整租', 'Private room': '私人房间', 'Shared room': '合住'}
        reply = (f'📊 **{district}** 区域 **{type_map.get(room_type)}** {beds}卧 智能定价建议：\n'
                 f'• 推荐定价：**${predicted}/晚**\n'
                 f'• 区域均价：${int(area_avg)}\n'
                 f'• 同类房源 {len(similar)} 套，均价 ${int(similar["price_num"].mean()) if len(similar) > 0 else int(area_avg)}\n'
                 f'• 建议浮动区间：${round(predicted*0.85)} ~ ${round(predicted*1.15)}')
        return jsonify({'reply': reply, 'type': 'text'})

    # 3. 支付/优惠券/积分
    if any(k in msg for k in ['支付', '付款', '怎么付']):
        return jsonify({
            'reply': '💳 **支持三种支付方式**：\n• 支付宝（扫码）\n• 微信支付（扫码）\n• 银行卡（VISA/Master）\n\n下单流程：\n1. 在房源卡片点【立即预订】\n2. 选择日期、人数、可叠加积分+优惠券\n3. 选择支付方式，完成模拟支付\n\n💡 每消费 $1 可返 10 积分，100积分 = $1',
            'type': 'text', 'action': 'open_demo'
        })
    if any(k in msg for k in ['优惠券', '优惠', '券', '折扣']):
        return jsonify({
            'reply': '🎟 优惠券中心：\n• 满$200减$50 新用户券\n• 9折券（满$100）\n• 8折券（满$300）\n• 满$300减$30\n• 满$500减$100\n\n点击右上头像 → "我的优惠券" → "领取中心" 即可领取。',
            'type': 'text', 'action': 'open_coupons'
        })
    if any(k in msg for k in ['积分', 'point']):
        pts_info = ''
        if user_id:
            db = get_db()
            pts = _get_or_init_points(db, user_id)
            pts_info = f'\n\n你当前积分：**{pts["balance"]}** 分（≈ ${pts["balance"] * 0.01:.2f}）'
        return jsonify({
            'reply': '🎯 积分规则：\n• 注册即送 200 积分\n• 每消费 $1 返 10 积分\n• 100积分 = $1，单订单最多抵扣 30%\n• 退款时积分原路返还' + pts_info,
            'type': 'text'
        })

    # 4. 退款
    if any(k in msg for k in ['退款', '退订', '取消订单']):
        return jsonify({
            'reply': '🔄 退款流程：\n1. 进入"我的订单"\n2. 选择已支付订单 → 申请退款\n3. 填写退款原因\n4. 系统1-3秒模拟到账\n\n退款后：原订单积分扣回、消费券恢复可用。',
            'type': 'text', 'action': 'open_orders'
        })

    # 5. 统计概览
    if any(k in msg for k in ['多少房源', '总览', '数据', '概况', 'stats']):
        avg = round(float(df_listings['price_num'].mean()))
        return jsonify({
            'reply': f'📊 系统数据概览：\n• 房源总数：{len(df_listings):,} 套\n• 区域数：{df_listings["neighbourhood_cleansed"].nunique()} 个\n• 平均价格：${avg}/晚\n• 总评论数：{total_reviews_count:,} 条\n• ML模型准确率：R² = 0.88',
            'type': 'text'
        })

    # 6. 默认引导
    return jsonify({
        'reply': '你好！我是 Airbnb 智能助手，可以帮你：\n\n🏠 **找房**：「帮我找Eixample 100美元以下的整租」\n💰 **估价**：「Gracia区2卧整租值多少」\n🎟 **优惠券**：「有什么优惠券」\n💳 **支付**：「怎么付款」\n🔄 **退款**：「怎么退款」\n📊 **数据**：「多少房源」\n\n直接告诉我你的需求即可~',
        'type': 'text'
    })

# ========== 平台工作人员系统 ==========

# 安全修复：工作人员/管理员认证装饰器 (VULN-05)
import functools
def require_role(*roles):
    """认证装饰器：验证请求中携带有效的角色凭证（HMAC签名）"""
    def decorator(f):
        @functools.wraps(f)
        def wrapped(*args, **kwargs):
            auth = request.headers.get('Authorization', '')
            token = request.args.get('token', '')
            secret = auth.replace('Bearer ', '') if auth.startswith('Bearer ') else token
            if not secret:
                return jsonify({'error': '未提供认证凭证', 'code': 401}), 401
            result = verify_token(secret)
            if not result:
                return jsonify({'error': '凭证无效或签名错误', 'code': 401}), 401
            _, user_id, role, ts = result
            if role not in roles:
                return jsonify({'error': '权限不足', 'code': 403}), 403
            import time
            if time.time() - ts > 86400:
                return jsonify({'error': '凭证已过期', 'code': 401}), 401
            g.auth_user_id = user_id
            g.auth_role = role
            return f(*args, **kwargs)
        return wrapped
    return decorator

@app.route('/api/staff/login', methods=['POST'])
@rate_limit(max_requests=10, window_seconds=60)
def staff_login():
    """平台工作人员登录"""
    data = request.json or {}
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    if not email or not password:
        return jsonify({'error': '请输入邮箱和密码'}), 400
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email=? AND role='staff'", (email,)).fetchone()
    if not user or not verify_password(password, user['password']):
        return jsonify({'error': '账号或密码错误'}), 401
    # 安全修复：登录成功返回带HMAC签名的认证token
    import base64, time as _time
    token_payload = base64.b64encode(f"{user['id']}:{user['role']}:{_time.time()}".encode()).decode()
    token = sign_token(token_payload)
    return jsonify({
        'success': True,
        'token': token,
        'user': {
            'id': user['id'], 'name': user['name'], 'email': user['email'],
            'role': user['role'], 'avatar': user['avatar']
        }
    })

@app.route('/api/staff/dashboard')
@require_role('staff', 'admin')
def staff_dashboard():
    """平台工作人员仪表盘"""
    db = get_db()
    total_users = db.execute("SELECT COUNT(*) FROM users WHERE role IN ('tourist','host')").fetchone()[0]
    total_staff = db.execute("SELECT COUNT(*) FROM users WHERE role='staff'").fetchone()[0]
    total_complaints = db.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
    pending_complaints = db.execute("SELECT COUNT(*) FROM complaints WHERE status='pending'").fetchone()[0]
    resolved_complaints = db.execute("SELECT COUNT(*) FROM complaints WHERE status='resolved'").fetchone()[0]
    total_payments = db.execute("SELECT COUNT(*) FROM payments WHERE status='paid'").fetchone()[0]
    total_revenue = db.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='paid'").fetchone()[0]
    total_messages = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    avg_response = round(total_complaints * 0.3, 1)  # 模拟平均响应时间(分钟)
    satisfaction = round(94.5 + random.random() * 4, 1)  # 模拟满意度

    # 近7天投诉趋势
    daily_complaints = []
    for i in range(6, -1, -1):
        date_str = f"'{datetime.now().strftime('%Y-%m-%d')}'"
        count = db.execute(
            "SELECT COUNT(*) FROM complaints WHERE date(created_at) = date('now', ? || ' days')",
            (f'-{i}',)
        ).fetchone()[0]
        daily_complaints.append({'day': f'{i}天前', 'count': count})

    return jsonify({
        'total_users': total_users,
        'total_staff': total_staff,
        'total_complaints': total_complaints,
        'pending_complaints': pending_complaints,
        'resolved_complaints': resolved_complaints,
        'total_payments': total_payments,
        'total_revenue': round(total_revenue, 2),
        'total_messages': total_messages,
        'avg_response_time': avg_response,
        'satisfaction_rate': satisfaction,
        'daily_complaints': daily_complaints
    })

@app.route('/api/staff/tickets')
@require_role('staff', 'admin')
def staff_tickets():
    """客服工单列表（投诉管理）"""
    status = request.args.get('status', '')
    db = get_db()
    if status:
        rows = db.execute("SELECT * FROM complaints WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()
    else:
        rows = db.execute("SELECT * FROM complaints ORDER BY created_at DESC").fetchall()
    tickets = [dict(r) for r in rows]
    return jsonify({'tickets': tickets, 'total': len(tickets)})

@app.route('/api/staff/ticket/<ticket_id>', methods=['PUT'])
@require_role('staff', 'admin')
def staff_handle_ticket(ticket_id):
    """处理工单"""
    data = request.json or {}
    new_status = data.get('status', '')
    response = data.get('response', '')
    staff_name = data.get('staff_name', '客服')
    db = get_db()
    existing = db.execute("SELECT * FROM complaints WHERE id=?", (ticket_id,)).fetchone()
    if not existing:
        return jsonify({'error': '工单未找到'}), 404
    if new_status in ('resolved', 'rejected', 'processing'):
        db.execute("UPDATE complaints SET status=?, response=?, updated_at=datetime('now','localtime') WHERE id=?",
                   (new_status, f'[{staff_name}] {response}', ticket_id))
    db.commit()
    return jsonify({'success': True, 'message': '工单已更新'})

@app.route('/api/staff/users')
@require_role('staff', 'admin')
def staff_users():
    """用户管理"""
    role = request.args.get('role', '')
    search = request.args.get('search', '')
    db = get_db()
    if search:
        rows = db.execute("SELECT id, name, email, role, avatar, created_at FROM users WHERE (name LIKE ? OR email LIKE ?) AND role != 'staff' ORDER BY created_at DESC",
                           (f'%{search}%', f'%{search}%')).fetchall()
    elif role:
        rows = db.execute("SELECT id, name, email, role, avatar, created_at FROM users WHERE role=? ORDER BY created_at DESC", (role,)).fetchall()
    else:
        rows = db.execute("SELECT id, name, email, role, avatar, created_at FROM users WHERE role != 'staff' ORDER BY created_at DESC").fetchall()
    users = [dict(r) for r in rows]
    return jsonify({'users': users, 'total': len(users)})

@app.route('/api/staff/user/<user_id>', methods=['PUT'])
@require_role('staff', 'admin')
def staff_update_user(user_id):
    """更新用户信息（封禁/解封等）"""
    data = request.json or {}
    action = data.get('action', '')
    db = get_db()
    if action == 'ban':
        db.execute("UPDATE users SET role='banned' WHERE id=? AND role != 'staff'", (user_id,))
        db.commit()
        return jsonify({'success': True, 'message': '用户已封禁'})
    elif action == 'unban':
        db.execute("UPDATE users SET role='tourist' WHERE id=? AND role='banned'", (user_id,))
        db.commit()
        return jsonify({'success': True, 'message': '用户已解封'})
    return jsonify({'error': '无效操作'}), 400

@app.route('/api/staff/payments')
@require_role('staff', 'admin')
def staff_payments():
    """交易记录管理"""
    status = request.args.get('status', '')
    db = get_db()
    if status:
        rows = db.execute("SELECT * FROM payments WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()
    else:
        rows = db.execute("SELECT * FROM payments ORDER BY created_at DESC LIMIT 100").fetchall()
    payments = [dict(r) for r in rows]
    return jsonify({'payments': payments, 'total': len(payments)})

@app.route('/api/staff/refund', methods=['POST'])
@require_role('staff', 'admin')
def staff_refund():
    """处理退款"""
    data = request.json or {}
    payment_id = data.get('payment_id', '')
    reason = data.get('reason', '')
    staff_name = data.get('staff_name', '客服')
    if not payment_id:
        return jsonify({'error': '缺少payment_id'}), 400
    db = get_db()
    payment = db.execute("SELECT * FROM payments WHERE id=? AND status='paid'", (payment_id,)).fetchone()
    if not payment:
        return jsonify({'error': '订单不存在或未支付'}), 404
    db.execute("UPDATE payments SET status='refunded' WHERE id=?", (payment_id,))
    # 记录退款到投诉表
    db.execute("""INSERT INTO complaints (id, user_id, user_name, type, listing_id, listing_name, description, contact, status, response)
                  VALUES (?,?,?,?,?,?,?,?,?,?)""",
               ('refund_' + uuid.uuid4().hex[:8], payment['user_id'], payment['user_name'],
                '退款申请', payment['listing_id'], payment['listing_name'],
                f'退款金额: ${payment["amount"]}. 原因: {reason}',
                '', 'resolved', f'[{staff_name}] 退款已处理'))
    db.commit()
    return jsonify({'success': True, 'message': f'退款 ${payment["amount"]} 已处理'})

@app.route('/api/announcements', methods=['GET'])
def get_announcements():
    """获取最新公告（公开接口，用户端弹窗用）"""
    db = get_db()
    try:
        rows = db.execute("SELECT id, title, content, author, created_at FROM announcements ORDER BY created_at DESC LIMIT 10").fetchall()
        return jsonify({'announcements': [dict(r) for r in rows]})
    except (sqlite3.OperationalError):
        return jsonify({'announcements': []})

@app.route('/api/staff/announcements', methods=['GET', 'POST'])
@require_role('staff', 'admin')
def staff_announcements():
    """公告管理"""
    if request.method == 'GET':
        db = get_db()
        try:
            rows = db.execute("SELECT * FROM announcements ORDER BY created_at DESC").fetchall()
            return jsonify({'announcements': [dict(r) for r in rows]})
        except (sqlite3.OperationalError):
            return jsonify({'announcements': []})
    else:
        data = request.json or {}
        title = data.get('title', '')
        content = data.get('content', '')
        author = data.get('author', '管理员')
        if not title or not content:
            return jsonify({'error': '标题和内容不能为空'}), 400
        db = get_db()
        try:
            db.execute("""INSERT INTO announcements (id, title, content, author, created_at)
                          VALUES (?,?,?,?,datetime('now','localtime'))""",
                       ('ann_' + uuid.uuid4().hex[:8], title, content, author))
            db.commit()
        except (sqlite3.IntegrityError, sqlite3.OperationalError):
            db.execute("""CREATE TABLE IF NOT EXISTS announcements (
                id TEXT PRIMARY KEY, title TEXT, content TEXT, author TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now','localtime'))
            )""")
            db.execute("""INSERT INTO announcements (id, title, content, author, created_at)
                          VALUES (?,?,?,?,datetime('now','localtime'))""",
                       ('ann_' + uuid.uuid4().hex[:8], title, content, author))
            db.commit()
        return jsonify({'success': True, 'message': '公告已发布'})

# ========== 管理员系统 ==========

# 安全修复：使用更强的管理员密码 (VULN-04)
# 注意：生产环境应使用环境变量存储凭证，如 os.environ.get('ADMIN_PASSWORD')
ADMIN_ACCOUNT = {
    'email': 'admin@airbnb.com',
    'password': hash_password('Admin@2024Secure!'),
    'name': '系统管理员'
}

# 管理员也支持使用已有员工账号登录
ADMIN_STAFF_EMAILS = ['manager@airbnb.com', 'admin@airbnb.com']

@app.route('/api/admin/login', methods=['POST'])
@rate_limit(max_requests=10, window_seconds=60)
def admin_login():
    """管理员登录"""
    data = request.json or {}
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')

    # 优先匹配硬编码管理员账号
    if email == ADMIN_ACCOUNT['email'] and verify_password(password, ADMIN_ACCOUNT['password']):
        import base64, time as _time
        token_payload = base64.b64encode(f"admin_000:admin:{_time.time()}".encode()).decode()
        token = sign_token(token_payload)
        return jsonify({
            'success': True,
            'token': token,
            'admin': {'name': ADMIN_ACCOUNT['name'], 'email': ADMIN_ACCOUNT['email']}
        })
    # 兼容：使用员工账号登录管理员后台
    if email in ADMIN_STAFF_EMAILS:
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email=? AND role='staff'", (email,)).fetchone()
        if user and verify_password(password, user['password']):
            import base64, time as _time
            token_payload = base64.b64encode(f"{user['id']}:{user['role']}:{_time.time()}".encode()).decode()
            token = sign_token(token_payload)
            return jsonify({
                'success': True,
                'token': token,
                'admin': {'name': user['name'], 'email': user['email']}
            })
    return jsonify({'error': '管理员账号或密码错误'}), 401

@app.route('/api/admin/dashboard')
@require_role('admin')
def admin_dashboard():
    """管理员仪表盘数据"""
    db = get_db()
    total_users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total_complaints = db.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
    pending_complaints = db.execute("SELECT COUNT(*) FROM complaints WHERE status='pending'").fetchone()[0]

    return jsonify({
        'total_listings': len(df_listings),
        'total_reviews': total_reviews_count,
        'total_calendar': len(calendar_agg),
        'total_complaints': total_complaints,
        'pending_complaints': pending_complaints,
        'total_users': total_users,
        'avg_price': round(float(df_listings['price_num'].mean()), 2),
        'avg_rating': round(float(df_listings['review_scores_rating'].mean()), 2),
        'districts': len(df_listings['neighbourhood_cleansed'].unique()),
        'room_types': df_listings['room_type'].value_counts().to_dict(),
        'top_districts': df_listings['neighbourhood_cleansed'].value_counts().head(10).to_dict(),
        'price_distribution': {
            'min': round(float(df_listings['price_num'].quantile(0.05)), 0),
            'q25': round(float(df_listings['price_num'].quantile(0.25)), 0),
            'median': round(float(df_listings['price_num'].median()), 0),
            'q75': round(float(df_listings['price_num'].quantile(0.75)), 0),
            'max': round(float(df_listings['price_num'].quantile(0.95)), 0),
        }
    })

@app.route('/api/admin/listings')
@require_role('admin')
def admin_listings():
    """管理员查看房源列表"""
    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))
    per_page = min(per_page, 100)
    per_page = max(per_page, 1)
    search = request.args.get('search', '')
    district = request.args.get('district', '')
    sort = request.args.get('sort', 'id')

    filtered = df_listings.copy()
    if search:
        filtered = filtered[filtered['name'].str.contains(search, case=False, na=False) | filtered['id'].astype(str).str.contains(search, na=False)]
    if district:
        filtered = filtered[filtered['neighbourhood_cleansed'] == district]

    sort_map = {'id': 'id', 'price': 'price_num', 'rating': 'review_scores_rating', 'reviews': 'number_of_reviews'}
    sort_col = sort_map.get(sort, 'id')
    ascending = sort != 'rating' and sort != 'reviews'
    filtered = filtered.sort_values(sort_col, ascending=ascending)

    total = len(filtered)
    start = (page - 1) * per_page
    page_data = filtered.iloc[start:start + per_page]

    listings = []
    for _, row in page_data.iterrows():
        listings.append({
            'id': int(row['id']),
            'name': str(row.get('name', ''))[:60],
            'price': round(float(row['price_num']), 0),
            'district': str(row.get('neighbourhood_cleansed', '')),
            'room_type': str(row.get('room_type', '')),
            'rating': round(float(row.get('review_scores_rating', 0)), 2),
            'reviews': int(row.get('number_of_reviews', 0)),
            'host_name': str(row.get('host_name', '')),
            'availability_365': int(row.get('availability_365', 0)),
        })

    return jsonify({
        'listings': listings,
        'total': total,
        'page': page,
        'total_pages': max(1, (total + per_page - 1) // per_page)
    })

@app.route('/api/admin/listing/<int:listing_id>', methods=['DELETE'])
@require_role('admin')
def admin_delete_listing(listing_id):
    """管理员删除房源"""
    global df_listings
    original_len = len(df_listings)
    df_listings = df_listings[df_listings['id'] != listing_id]
    if len(df_listings) < original_len:
        return jsonify({'success': True, 'message': f'房源 {listing_id} 已删除'})
    return jsonify({'error': '房源未找到'}), 404

@app.route('/api/admin/complaints')
@require_role('admin')
def admin_complaints():
    """管理员查看所有投诉"""
    status = request.args.get('status', '')
    db = get_db()
    if status:
        rows = db.execute("SELECT * FROM complaints WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()
        total = db.execute("SELECT COUNT(*) FROM complaints WHERE status=?", (status,)).fetchone()[0]
    else:
        rows = db.execute("SELECT * FROM complaints ORDER BY created_at DESC LIMIT 100").fetchall()
        total = db.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
    pending = db.execute("SELECT COUNT(*) FROM complaints WHERE status='pending'").fetchone()[0]
    resolved = db.execute("SELECT COUNT(*) FROM complaints WHERE status='resolved'").fetchone()[0]
    complaints = [dict(r) for r in rows]
    return jsonify({
        'complaints': complaints,
        'total': total,
        'pending': pending,
        'resolved': resolved,
    })

@app.route('/api/admin/complaint/<complaint_id>', methods=['PUT'])
@require_role('admin')
def admin_update_complaint(complaint_id):
    """管理员处理投诉"""
    data = request.json or {}
    new_status = data.get('status', '')
    response = data.get('response', '')

    db = get_db()
    existing = db.execute("SELECT * FROM complaints WHERE id=?", (complaint_id,)).fetchone()
    if not existing:
        return jsonify({'error': '投诉未找到'}), 404

    if new_status in ('resolved', 'rejected'):
        db.execute("UPDATE complaints SET status=?, response=?, updated_at=datetime('now','localtime') WHERE id=?",
                   (new_status, response, complaint_id))
    elif response:
        db.execute("UPDATE complaints SET response=?, updated_at=datetime('now','localtime') WHERE id=?",
                   (response, complaint_id))
    db.commit()
    return jsonify({'success': True, 'message': '投诉已更新'})

@app.route('/api/admin/users')
@require_role('admin')
def admin_users():
    """管理员查看用户列表"""
    db = get_db()
    rows = db.execute("SELECT id, name, email, role, avatar, created_at FROM users ORDER BY created_at DESC LIMIT 100").fetchall()
    users = [dict(r) for r in rows]
    return jsonify({'users': users, 'total': len(users)})

@app.route('/api/admin/user/<user_id>', methods=['DELETE'])
@require_role('admin')
def admin_delete_user(user_id):
    """管理员删除用户"""
    db = get_db()
    result = db.execute("DELETE FROM users WHERE id=?", (user_id,))
    db.commit()
    if result.rowcount > 0:
        return jsonify({'success': True, 'message': '用户已删除'})
    return jsonify({'error': '用户未找到'}), 404

@app.route('/api/admin/reviews')
@require_role('admin')
def admin_reviews():
    """管理员查看评论统计"""
    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 20))
    per_page = min(per_page, 100)
    per_page = max(per_page, 1)
    # 使用预聚合的评论摘要
    review_counts = review_agg.sort_values('review_count', ascending=False)
    total = len(review_counts)
    page_data = review_counts.iloc[(page-1)*per_page : page*per_page]

    results = []
    for _, row in page_data.iterrows():
        lid = int(row['listing_id'])
        listing = df_listings[df_listings['id'] == lid]
        name = str(listing.iloc[0]['name'])[:50] if not listing.empty else '未知房源'
        results.append({
            'listing_id': lid,
            'listing_name': name,
            'review_count': int(row['review_count'])
        })

    return jsonify({
        'reviews': results,
        'total': total,
        'page': page,
        'total_pages': max(1, (total + per_page - 1) // per_page)
    })

# ========== 全局异常处理 (VULN-16) ==========

@app.errorhandler(404)
def not_found(e):
    """404 错误处理，返回 JSON 格式"""
    return jsonify({'error': '资源未找到'}), 404

@app.errorhandler(405)
def method_not_allowed(e):
    """405 错误处理，返回 JSON 格式"""
    return jsonify({'error': '请求方法不允许'}), 405

@app.errorhandler(500)
def internal_error(e):
    """500 错误处理，不暴露堆栈信息"""
    return jsonify({'error': '服务器内部错误'}), 500

@app.errorhandler(Exception)
def handle_exception(e):
    """全局未捕获异常处理，返回安全的 JSON 错误响应"""
    logger.error("Unhandled exception: %s", e, exc_info=True)
    return jsonify({'error': '服务器内部错误'}), 500

@app.before_request
def disallow_trace():
    """拒绝TRACE方法，防止XST攻击"""
    if request.method == 'TRACE':
        return jsonify({'error': 'Method not allowed'}), 405

if __name__ == '__main__':
    print("=" * 50)
    print("  StaySmart - Airbnb 智能推荐与定价系统")
    print(f"  房源数据: {len(df_listings)} 条")
    print(f"  日历摘要: {len(calendar_agg)} 条")
    print(f"  评论摘要: {len(review_agg)} 条")
    print("=" * 50)

    import threading

    def _run_server():
        app.run(host='127.0.0.1', port=5000, debug=False, use_reloader=False)

    server_thread = threading.Thread(target=_run_server, daemon=True)
    server_thread.start()

    # Wait for Flask to start
    import time
    for _ in range(20):
        try:
            import urllib.request
            urllib.request.urlopen('http://127.0.0.1:5000/app')
            break
        except Exception:
            time.sleep(0.3)

    # Launch native desktop window (no browser needed)
    try:
        import webview
        print("  Launching desktop window...")
        print("=" * 50)
        webview.create_window(
            'StaySmart - Airbnb 智能推荐与定价系统',
            'http://127.0.0.1:5000/app',
            width=1400,
            height=900,
            min_size=(800, 600),
            text_select=True,
        )
        webview.start(debug=False)
    except ImportError:
        print("  pywebview not found, opening in browser...")
        print("=" * 50)
        import webbrowser
        webbrowser.open('http://127.0.0.1:5000/app')
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
