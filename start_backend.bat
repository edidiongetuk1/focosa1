@echo off
echo Installing dependencies...
pip install fastapi uvicorn[standard] passlib[bcrypt] python-jose[cryptography] pydantic[email]
echo.
echo Starting FOCOSA Backend...
python main.py
pause
