@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt
python -m streamlit run web_app.py --server.port 8501
pause
