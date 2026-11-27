@echo off
cd /d "%~dp0"
if not exist "WasteSorting.exe" (
  echo WasteSorting.exe is missing. Build the Windows executable first.
  pause
  exit /b 1
)
start "" /b "%~dp0WasteSorting.exe" --camera-bridge
set "PATH=%LOCALAPPDATA%\Programs\DockerDesktop\resources\bin;%ProgramFiles%\Docker\Docker\resources\bin;%PATH%"
docker compose up --build
pause
