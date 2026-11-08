@echo off
rem Puts the latest code live: tests, builds the app, restarts the backend. See scripts\update.ps1.
rem   update                          test, build, restart
rem   update -Commit "What changed"   the same, and commit first
powershell -NoProfile -ExecutionPolicy Bypass -File "C:\MomLLM\scripts\update.ps1" %*
