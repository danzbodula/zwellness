@echo off
rem Starts Z Wellness on fake data: the backend in one window, a ready command window in another.
rem Double-click this file, or run it from a terminal.
cd /d C:\MomLLM
if not exist .venv\Scripts\momllm.exe (
    echo Setup isn't finished. See README.md.
    exit /b 1
)
start "Z Wellness backend - leave open" cmd /k "cd /d C:\MomLLM && set MOMLLM_ENV=dev&& .venv\Scripts\momllm.exe serve"
start "Z Wellness" cmd /k "cd /d C:\MomLLM && set MOMLLM_ENV=dev&& set PATH=C:\MomLLM\.venv\Scripts;%PATH%&& echo Z Wellness is starting (fake data). Give it 5 seconds, then try: && echo   momllm status && echo   momllm sources && echo   momllm fp "berberine insulin resistance" && echo   momllm protocol "insulin resistance" && echo See TRY-IT.md for the full tour."
