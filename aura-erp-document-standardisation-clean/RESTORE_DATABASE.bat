@echo off
rem Restores backend\db.sqlite3 from a file in the backups folder. The current database is saved first.
title Aura ERP - Restore database
set "HERE=%~dp0"
if not exist "%HERE%backups" ( echo No backups folder found. & pause & exit /b 1 )
echo Available backups:
dir /b "%HERE%backups\*.sqlite3"
echo.
set /p FILE=Type the backup file name to restore (e.g. db_20261130_1000.sqlite3): 
if not exist "%HERE%backups\%FILE%" ( echo File not found. & pause & exit /b 1 )
echo Close the two Aura ERP black windows before continuing.
choice /c YN /m "Replace the current database with %FILE%"
if errorlevel 2 exit /b 0
if exist "%HERE%backend\db.sqlite3" copy "%HERE%backend\db.sqlite3" "%HERE%backups\before_restore.sqlite3" >nul
copy /y "%HERE%backups\%FILE%" "%HERE%backend\db.sqlite3" >nul
echo Restored. Start the app again with START_APP.bat
pause
