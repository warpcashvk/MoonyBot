@echo off
chcp 65001 >nul
title MoonyBot
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe"
if not exist "%PY%" set "PY=py"
set PYTHONIOENCODING=utf-8
:boucle
echo [%date% %time%] Demarrage de MoonyBot...
"%PY%" bot.py
if %errorlevel%==2 (
  echo Active les intents dans le portail developpeur Discord, puis relance.
  exit /b
)
echo [%date% %time%] MoonyBot s'est arrete, redemarrage dans 10 secondes...
timeout /t 10 /nobreak >nul
goto boucle
