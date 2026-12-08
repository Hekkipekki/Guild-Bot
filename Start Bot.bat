@echo off
cd /d "%~dp0" || exit /b 1

echo Starting Guild Discord Bot...
echo Folder: %cd%
echo.

py bot.py

echo.
echo Bot stopped or crashed.
echo.
pause