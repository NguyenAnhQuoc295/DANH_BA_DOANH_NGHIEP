@echo off
cd /d "%~dp0"
set "IMM_BDA_LOGIN_USER=eric@bebetter.org.vn"
set "IMM_BDA_PASSWORD_HASH=pbkdf2_sha256$260000$bo857EQZq5ECZAOpG4lRNA==$KCApP2voEiSIzBx73z8v1YhRmRz6ZwWNdhcNnOPRtGs="
python -m uvicorn trangvang_exporter.main:app --host 127.0.0.1 --port 8010
