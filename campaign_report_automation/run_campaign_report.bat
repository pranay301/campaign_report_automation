@echo off
setlocal
cd /d "%~dp0"
python generate_report.py
set "REPORT_EXIT_CODE=%ERRORLEVEL%"
echo.
if not "%REPORT_EXIT_CODE%"=="0" echo Report generation stopped with error code %REPORT_EXIT_CODE%.
pause
exit /b %REPORT_EXIT_CODE%
