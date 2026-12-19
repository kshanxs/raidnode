@echo off
title RaidNode
rem Double-click to start RaidNode. The first run sets everything up by itself.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0launcher\bootstrap.ps1" %*
