@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .env (
  copy .env.example .env >nul
  echo Da tao file .env. Mo file .env, dan TELEGRAM_BOT_TOKEN tu @BotFather, luu lai roi chay lai run.bat
  notepad .env
  pause
  exit /b
)
if not exist .venv (
  echo Dang cai dat lan dau...
  python -m venv .venv || py -3 -m venv .venv
  .venv\Scripts\python -m pip install -q -r requirements.txt
)
echo Bot dang chay. Dong cua so nay de tat bot.
.venv\Scripts\python -m solwatch.bot
pause
