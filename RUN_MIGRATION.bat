@echo off
REM ================================================================
REM Logi to RDL Migration - Quick Run Script
REM ================================================================
echo.
echo ===============================================================
echo   LOGI TO RDL MIGRATION TOOL
echo ===============================================================
echo.
echo Starting migration...
echo.

REM Activate virtual environment and run migration
call venv\Scripts\activate.bat
python main.py %*

echo.
echo ===============================================================
echo   Migration Complete!
echo ===============================================================
echo.
echo Check results:
echo   - Generated .rdl files: output\
echo   - Migration reports: reports\
echo   - Logs: logs\migration.log
echo.
pause
