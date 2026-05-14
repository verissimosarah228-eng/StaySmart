# StaySmart - Airbnb 智能推荐与定价系统

> 🏠 基于机器学习的 Barcelona Airbnb 房源数据分析、智能推荐与定价系统
>
> 📚 PBL项目三 - 完整项目式学习成果，涵盖数据分析、机器学习建模、Web系统开发、安全防护、应用部署全流程

---

## 📋 项目概述

StaySmart 是一个面向 **Airbnb 巴塞罗那房源市场** 的智能分析平台，基于 Inside Airbnb 平台数据（2024年12月采集，17,653条房源、644万条日历记录、41万条评论），提供以下核心功能：

| 用户角色 | 功能定位 |
|----------|----------|
| 🧳 **游客** | 多条件房源筛选 + 三种智能推荐策略（基于内容/协同过滤/混合） |
| 🏡 **房东** | 智能定价建议 + 市场对比分析 + 房源发布 |
| 🔧 **管理员** | 用户管理 + 投诉处理 + 公告系统 + 数据统计 |

### 📊 数据概览

- **房源数据**: 17,653 条（73个区域，价格范围 $17~$350/晚）
- **日历记录**: 6,443,345 条（平均日价 $115.34，可用率 52.4%）
- **评论数据**: 411,371 条（评分均值 89.94/100）
- **超级房东**: 704 位（占比 4%）

---

## 🛠️ 技术栈

| 层级 | 技术 |
|------|------|
| **后端框架** | Flask 3.0 + Jinja2 模板引擎 |
| **数据处理** | Pandas + NumPy |
| **数据库** | SQLite（用户/订单/投诉等 9+ 张表） |
| **机器学习** | Scikit-learn + XGBoost + LightGBM |
| **前端样式** | Bootstrap 5 + Tailwind CSS（离线） + 暗色奢华主题 |
| **前端交互** | Vanilla JavaScript（SPA 单页应用） |
| **安全机制** | HMAC-SHA256 Token + PBKDF2 密码哈希 + CORS + CSP + 速率限制 |
| **桌面打包** | pywebview (EdgeChromium) + PyInstaller |
| **云端部署** | PythonAnywhere |

---

## 📁 项目结构

```
StaySmart/
├── app.py                  # Flask 主应用 (73个API路由, ~2970行)
├── config.py               # 项目配置文件
├── requirements.txt        # Python 依赖清单
├── wsgi.py                 # PythonAnywhere WSGI 入口
├── deploy.sh               # 一键部署脚本 (PythonAnywhere)
├── start.bat               # Windows 桌面启动脚本
├── build_exe.bat           # Windows EXE 打包脚本
├── StaySmart_onefile.spec  # PyInstaller 打包配置
│
├── data_deploy/            # 部署用数据集
│   ├── listings.csv        # 房源数据 (17,653条)
│   ├── calendar_summary.csv
│   ├── calendar_monthly.csv
│   └── reviews_summary.csv
│
├── models/                 # 机器学习模型
│   ├── train_model.py      # 模型训练脚本 v1 (926行)
│   ├── train_model_v2.py   # 模型训练脚本 v2 跨平台版 (1047行)
│   └── analysis_results.json # 模型评估结果 & 统计数据
│
├── services/               # 业务逻辑模块
│   ├── recommendation.py   # 推荐引擎 (643行)
│   └── price_predictor.py  # 智能定价模块 (388行)
│
├── templates/              # Jinja2 HTML 模板
│   ├── base.html           # 基础布局
│   ├── index.html          # 首页
│   ├── user_mode.html      # 游客模式 - 房源推荐
│   ├── host_mode.html      # 房东模式 - 智能定价
│   └── listing_detail.html # 房源详情
│
├── static/                 # 静态资源
│   ├── airbnb_system.html  # 前端单页应用 (SPA)
│   ├── enhance.css         # 暗色奢华主题样式
│   ├── images/             # 图片资源 (城市+房源)
│   └── vendor/             # 离线第三方资源
│       ├── tailwind.js     # Tailwind CSS
│       └── fonts/          # Google Fonts 本地化 (27个字体文件)
│
└── docs/                   # 文档
    └── review-notes/       # PBL项目三 复习笔记 (Obsidian Vault)
        ├── 首页.md
        ├── 01-数据分析基础/
        ├── 02-探索性数据分析/
        ├── 03-特征工程/
        ├── 04-机器学习模型/
        ├── 05-Web系统开发/
        ├── 06-安全防护/
        ├── 07-应用打包与部署/
        ├── 08-测试/
        ├── 09-高频考点速记/
        └── 附件/
```

---

## 🚀 快速启动

### 本地开发

```bash
# 1. 克隆仓库
git clone https://github.com/YOUR_USERNAME/StaySmart.git
cd StaySmart

# 2. 安装依赖
pip install -r requirements.txt

# 3. 启动系统
python app.py
# 访问 http://localhost:5000
```

### PythonAnywhere 部署

```bash
# 使用一键部署脚本
bash deploy.sh
```

### Windows 桌面应用

```bash
# 运行打包脚本生成独立 EXE
build_exe.bat
```

---

## 🤖 机器学习模型

### 模型训练流程

```
数据读取与清洗 → EDA 可视化 (12张图表) → 特征工程 (88个特征) → 建模 → 评估
```

### 七种模型对比

| 模型 | R² | RMSE |
|------|-----|------|
| **Gradient Boosting** ⭐ | **0.8825** | **$23.74** |
| XGBoost | 0.8801 | $24.02 |
| LightGBM | 0.8789 | $24.18 |
| Random Forest | 0.8534 | $26.87 |
| Ridge | 0.7234 | $37.62 |
| Lasso | 0.7102 | $38.41 |
| Linear Regression | 0.7198 | $37.93 |

### 特征工程

构建了 **6大类共88个特征**：
- 30个设施特征（WiFi、空调、厨房等）
- 文本长度特征（名称/描述长度）
- 房东特征（超级房东、房源数量）
- 位置特征（区域独热编码）
- 日历特征（可用天数、价格波动）
- 评论特征（评论数量、评分分布）

---

## 🔒 安全防护体系

| 安全措施 | 实现方式 |
|----------|----------|
| SQL 注入防御 | 参数化查询 |
| 密码安全 | PBKDF2-HMAC-SHA256 + 独立随机盐 |
| Token 签名 | HMAC-SHA256 |
| XSS 防御 | 输入过滤 + CSP 头 |
| HTTPS 通信 | HSTS 强制 |
| CORS 保护 | 白名单配置 |
| 暴力破解防护 | 速率限制 (60次/分钟) |
| 信息泄露防护 | 全局异常处理 + TRACE 禁用 |

---

## 📚 复习笔记

`docs/review-notes/` 目录包含完整的 PBL 项目三复习笔记（Obsidian Vault 格式），涵盖 9 个模块：

1. **数据分析基础** - 数据清洗与预处理（Pandas）
2. **探索性数据分析** - EDA 与数据可视化
3. **特征工程** - TF-IDF、编码、88个特征构建
4. **机器学习模型** - GBDT、7种模型对比、评估指标
5. **Web系统开发** - Flask、MVC、RESTful API
6. **安全防护** - SQL注入、XSS、Token、HTTPS
7. **应用打包与部署** - PyInstaller、pywebview、PythonAnywhere
8. **自动化测试** - Playwright、135项 E2E 测试
9. **高频考点速记** - 公式、选择题陷阱、简答题模板

---

## 📄 许可证

本项目仅用于学习和研究目的。

---

## 🙏 致谢

- 数据来源: [Inside Airbnb](http://insideairbnb.com/)
- 机器学习: Scikit-learn, XGBoost, LightGBM
- Web 框架: Flask
- 前端: Tailwind CSS, Bootstrap 5
