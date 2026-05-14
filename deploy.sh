#!/bin/bash
# StaySmart 一键部署脚本 - PythonAnywhere
# 使用方法: bash deploy.sh

echo "========================================="
echo "  StaySmart 一键部署"
echo "  包含功能: 公告弹窗、工作台、智能定价"
echo "========================================="

cd ~/workspace

# 检查是否在正确目录
if [ ! -f "app.py" ] && [ ! -d "pa_deploy" ]; then
    echo "[错误] 未找到 app.py 或 pa_deploy 目录！"
    echo "请确保在 ~/workspace 目录运行此脚本"
    exit 1
fi

# 如果存在 pa_deploy 目录，从中复制文件
if [ -d "pa_deploy" ]; then
    echo "[1/5] 从 pa_deploy 复制文件..."
    cp -f pa_deploy/app.py . 2>/dev/null
    cp -f pa_deploy/config.py . 2>/dev/null
    cp -f pa_deploy/wsgi.py . 2>/dev/null
    cp -f pa_deploy/requirements.txt . 2>/dev/null
    
    # 复制目录
    [ -d "pa_deploy/static" ] && cp -r pa_deploy/static/* static/ 2>/dev/null
    [ -d "pa_deploy/data_deploy" ] && cp -r pa_deploy/data_deploy/* data_deploy/ 2>/dev/null
    [ -d "pa_deploy/models" ] && cp -r pa_deploy/models/* models/ 2>/dev/null
    [ -d "pa_deploy/templates" ] && cp -r pa_deploy/templates/* templates/ 2>/dev/null
    [ -d "pa_deploy/services" ] && cp -r pa_deploy/services/* services/ 2>/dev/null
fi

# 创建必要的目录
echo "[2/5] 创建目录结构..."
mkdir -p static/images static/vendor/fonts
mkdir -p data_deploy models templates services

# 验证关键文件
echo "[3/5] 验证文件..."
ERRORS=0

if [ ! -f "app.py" ]; then 
    echo "  [错误] app.py 缺失"; ERRORS=$((ERRORS+1))
else
    echo "  [OK] app.py ($(ls -lh app.py | awk '{print $5}'))"
fi

if [ ! -f "static/airbnb_system.html" ]; then 
    echo "  [错误] static/airbnb_system.html 缺失"; ERRORS=$((ERRORS+1))
else
    echo "  [OK] static/airbnb_system.html ($(ls -lh static/airbnb_system.html | awk '{print $5}'))"
fi

if [ ! -f "static/vendor/tailwind.js" ]; then 
    echo "  [错误] static/vendor/tailwind.js 缺失"; ERRORS=$((ERRORS+1))
else
    echo "  [OK] static/vendor/tailwind.js"
fi

if [ ! -f "data_deploy/listings.csv" ]; then 
    echo "  [错误] data_deploy/listings.csv 缺失"; ERRORS=$((ERRORS+1))
else
    echo "  [OK] data_deploy/listings.csv ($(du -sh data_deploy/listings.csv | awk '{print $1}'))"
fi

if [ ! -f "templates/base.html" ]; then 
    echo "  [错误] templates/base.html 缺失"; ERRORS=$((ERRORS+1))
else
    echo "  [OK] templates/base.html"
fi

# 检查公告功能
echo "[4/5] 检查公告功能..."
if grep -q "def get_announcements" app.py 2>/dev/null; then
    echo "  [OK] 公告API已集成"
else
    echo "  [警告] 公告API未找到"
fi

if grep -q "announcementOverlay" static/airbnb_system.html 2>/dev/null; then
    echo "  [OK] 公告弹窗UI已集成"
else
    echo "  [警告] 公告弹窗UI未找到"
fi

# 安装依赖
echo "[5/5] 检查依赖..."
if ! python3 -c "import flask" 2>/dev/null; then
    echo "  安装依赖..."
    pip install -r requirements.txt --quiet
fi

# 清理
rm -rf pa_deploy

echo ""
if [ $ERRORS -eq 0 ]; then
    echo "========================================="
    echo "  部署成功！"
    echo "========================================="
    echo ""
    echo "文件清单:"
    echo "  app.py              $(ls -lh app.py 2>/dev/null | awk '{print $5}')"
    echo "  static/             $(du -sh static 2>/dev/null | awk '{print $1}')"
    echo "  data_deploy/        $(du -sh data_deploy 2>/dev/null | awk '{print $1}')"
    echo "  models/             $(du -sh models 2>/dev/null | awk '{print $1}')"
    echo "  templates/          $(du -sh templates 2>/dev/null | awk '{print $1}')"
    echo "  services/           $(du -sh services 2>/dev/null | awk '{print $1}')"
    echo ""
    echo "下一步:"
    echo "  1. 前往 PythonAnywhere Web 页面"
    echo "  2. 点击 'Reload' 按钮重载应用"
    echo "  3. 访问 https://zuiwen.pythonanywhere.com/app"
    echo ""
    echo "公告功能使用:"
    echo "  1. 登录工作台 (staff@airbnb.com / 123456)"
    echo "  2. 点击 '📢 公告管理' 标签"
    echo "  3. 填写标题和内容，点击'发布公告'"
    echo "  4. 用户访问时将自动弹出公告"
else
    echo "[警告] 有 $ERRORS 个文件缺失，请检查上方错误信息"
    exit 1
fi
