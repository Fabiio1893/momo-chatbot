@echo off
setlocal

cd /d "%~dp0"

echo Starting MOMo Ontology Chatbot...
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found on PATH.
  echo Please install Python or start the chatbot from a terminal where Python is available.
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
echo Launching Streamlit...
echo Keep this window open while using the chatbot.
echo.

python -m streamlit run app.py

echo.
echo Chatbot stopped.
pause
