@echo off
cd /d "%~dp0"

echo ============================================
echo   USV AprilTag Monitor - Build Script
echo ============================================
echo.

echo [1/3] Installing dependencies...
py -m pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo [ERROR] pip install failed. Check Python is on PATH.
    pause
    exit /b 1
)

echo [2/3] Cleaning old build...
if exist "dist" rmdir /s /q "dist"
if exist "build" rmdir /s /q "build"

echo [3/3] Building exe...
py -m PyInstaller USV_AprilTag_Monitor.spec --noconfirm
if errorlevel 1 (
    echo [ERROR] PyInstaller failed. See errors above.
    pause
    exit /b 1
)

echo.
if exist "dist\USV_AprilTag_Monitor.exe" (
    echo ============================================
    echo   BUILD SUCCESS
    echo   Output: dist\USV_AprilTag_Monitor.exe
    echo ============================================
) else (
    echo [ERROR] exe not found in dist folder.
)
pause
