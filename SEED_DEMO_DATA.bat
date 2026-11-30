@echo off
rem DEMO DATA for testing only (users for every role, sample master data, one WON quotation).
rem Do NOT run on a database that holds live business data.
title Aura ERP - Demo data
cd /d "%~dp0backend"
if not exist "venv\Scripts\python.exe" ( echo Run 1_SETUP.bat first. & pause & exit /b 1 )
choice /c YN /m "This adds DEMO users and records. Continue"
if errorlevel 2 exit /b 0
venv\Scripts\python.exe manage.py seed_demo
pause
