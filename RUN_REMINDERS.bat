@echo off
rem Sends due payment reminders (email + WhatsApp). Used by the scheduled task and can be double-clicked any time.
title Aura ERP - Payment reminders
cd /d "%~dp0backend"
if not exist "venv\Scripts\python.exe" ( echo Run 1_SETUP.bat first. & pause & exit /b 1 )
venv\Scripts\python.exe manage.py send_reminders >> "%~dp0reminders.log" 2>&1
if /i not "%~1"=="quiet" ( echo Reminder run finished. Details: reminders.log and the Payment Reminders screen. & pause )
