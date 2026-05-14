"""项目配置文件"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 数据目录
DATA_DIR = os.path.join(BASE_DIR, 'data')
LISTINGS_CSV = os.path.join(DATA_DIR, 'listings.csv')
CALENDAR_CSV = os.path.join(DATA_DIR, 'calendar.csv')
REVIEWS_CSV = os.path.join(DATA_DIR, 'reviews.csv')

# 模型目录
MODELS_DIR = os.path.join(BASE_DIR, 'models')
ANALYSIS_JSON = os.path.join(MODELS_DIR, 'analysis_results.json')

# Flask 配置
FLASK_HOST = '0.0.0.0'
FLASK_PORT = 5000
DEBUG = False

# 图片配置
MAX_UPLOAD_IMAGES = 10
MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10MB

# 分页配置
LISTINGS_PER_PAGE = 12
