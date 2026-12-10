@echo off
setlocal
cd /d "%~dp0.."
set PYTHONUTF8=1

if not exist ".venv\Scripts\python.exe" (
  echo [错误] 未找到虚拟环境，请先运行：
  echo   python -m venv .venv
  echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
  exit /b 1
)

".venv\Scripts\python.exe" -m workbench.cli pipeline
endlocal
