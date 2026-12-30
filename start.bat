@echo off
rem Windows launcher: runs start.ps1 (all logic and Persian text live there, UTF-8 with BOM)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
