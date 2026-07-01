@echo off
setlocal

cd /d "%~dp0"

echo Testing Neo4j connection from chatbot\.streamlit\secrets.toml...
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found on PATH.
  echo.
  pause
  exit /b 1
)

python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Dependency installation failed.
  echo.
  pause
  exit /b 1
)

echo.
python test_connection.py
echo.
pause
