@echo off
chcp 65001 >nul
title IDSS 智能糖尿病筛查系统

echo ==========================================
echo    IDSS 智能糖尿病筛查系统
echo    作者: 肖峰 202301080219
echo    湖南中医药大学 医学信息工程
echo ==========================================
echo.
echo [账号] admin / admin123   或   doctor / doctor123
echo [地址] http://localhost:5000
echo.
echo 服务启动中，请稍候...

set PY=C:\Users\11274\.workbuddy\binaries\python\versions\3.13.12\python.exe
set SCRIPT=%~dp0backend\app.py

ping 127.0.0.1 -n 3 >nul
start "" "http://localhost:5000"

"%PY%" -X utf8 "%SCRIPT%"
pause
