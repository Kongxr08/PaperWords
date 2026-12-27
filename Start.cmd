@echo off
cd /d "%~dp0"
if exist "%~dp0PaperWords-Agent-Preview.exe" (
  start "" "%~dp0PaperWords-Agent-Preview.exe"
  exit /b
)
if exist "%LOCALAPPDATA%\Programs\Python\Python315\pythonw.exe" (
  start "" "%LOCALAPPDATA%\Programs\Python\Python315\pythonw.exe" "%~dp0desktop.py"
  exit /b
)
if exist "%LOCALAPPDATA%\Programs\Python\Launcher\pyw.exe" (
  start "" "%LOCALAPPDATA%\Programs\Python\Launcher\pyw.exe" -3 "%~dp0desktop.py"
  exit /b
)
python desktop.py
if errorlevel 1 pause
