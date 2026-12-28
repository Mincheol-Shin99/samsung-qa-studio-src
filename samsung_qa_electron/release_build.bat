@echo off
chcp 65001 > nul
title Samsung QA Studio All-in-One Release Builder

cd /d "%~dp0"
echo [1/3] Syncing latest QA engine & UI code into bundle...
if exist "bundle\app_code" rmdir /s /q "bundle\app_code"
"C:\Users\WW\Python311\python.exe" prepare_bundle.py

echo [2/3] Cleaning previous dist folder...
if exist "dist" rmdir /s /q "dist"

echo [3/3] Building All-in-One Installer + Auto-Update Metadata (latest.yml)...
set CSC_IDENTITY_AUTO_DISCOVERY=false
call npx.cmd electron-builder --win nsis

echo.
echo ========================================================================
echo Build complete! Upload the following files to your update server:
echo   1. dist\Samsung QA Studio Setup [VERSION].exe
echo   2. dist\latest.yml
echo   3. dist\Samsung QA Studio Setup [VERSION].exe.blockmap
echo ========================================================================
pause
