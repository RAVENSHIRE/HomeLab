@echo off
rem Doppelklick-Start: fragt nach dem Laufwerksbuchstaben des Sticks.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Prepare-ProxmoxStick.ps1" %*
pause
