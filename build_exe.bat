@echo off
echo ============================================================
echo   StaySmart - Build Standalone Desktop App
echo   (Native window, no browser needed)
echo ============================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.8+
    pause
    exit /b 1
)

if not exist "venv" (
    echo [1/4] Creating virtual environment...
    python -m venv venv
    call venv\Scripts\activate.bat
) else (
    echo [1/4] Using existing venv...
    call venv\Scripts\activate.bat
)

echo [2/4] Installing dependencies...
pip install -r requirements.txt --quiet
pip install pyinstaller --quiet
pip install pythonnet --quiet

echo [3/4] Building standalone EXE (may take 3-5 min)...
if exist "build" rmdir /s /q build
if exist "dist" rmdir /s /q dist
pyinstaller --clean StaySmart_onefile.spec

echo [4/4] Done!
echo.
echo ============================================================
echo   Output: dist\StaySmart.exe
echo ============================================================
echo.
echo   Double-click StaySmart.exe to launch!
echo   A native desktop window will open automatically.
echo   No browser required!
echo.
pause
