@echo off
echo Starting Landline Validity Checker...

:: Start Streamlit in background
start "Streamlit" cmd /k "streamlit run streamlit_app.py"

:: Wait 3 seconds for Streamlit to start
timeout /t 3 /noisy >nul

:: Start Cloudflare Tunnel
echo.
echo Your public link will appear below. Share it with friends!
echo.
C:\cloudflared\cloudflared.exe tunnel --url http://localhost:8501