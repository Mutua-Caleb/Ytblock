@echo off
REM Wrapper used by Task Scheduler to start the Windows agent at boot.
REM Edit the values below or set them as system env vars before installing the task.

if "%CONTROL_URL%"=="" set CONTROL_URL=https://your-controller.example.com
if "%CONTROL_TOKEN%"=="" set CONTROL_TOKEN=replace-with-secret-token
if "%DEVICE_ID%"=="" set DEVICE_ID=my-windows-pc
if "%POLL_INTERVAL%"=="" set POLL_INTERVAL=5

cd /d "%~dp0\.."

REM Prefer the venv python if present, else fall back to system py launcher
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m agent.windows_agent
) else (
    py -m agent.windows_agent
)
