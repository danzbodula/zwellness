@echo off
rem Opens Z Wellness through the SSH tunnel. Keep this window open while you use the app.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0open-z-wellness.ps1"
