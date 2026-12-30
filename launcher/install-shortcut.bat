@echo off
rem One-time: creates the desktop shortcut. All logic is in install-shortcut.ps1 (UTF-8 with BOM).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-shortcut.ps1"
