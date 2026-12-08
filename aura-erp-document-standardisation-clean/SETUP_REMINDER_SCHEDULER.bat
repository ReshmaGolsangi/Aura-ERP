@echo off
rem Creates two Windows scheduled tasks (09:00 and 17:00 daily) that run RUN_REMINDERS.bat.
rem 09:00 + 17:00 gives the "twice daily when overdue" behaviour. The PC must be on at those times.
title Aura ERP - Install reminder scheduler
set "HERE=%~dp0"
schtasks /create /tn "AuraERP Reminders 0900" /tr "\"%HERE%RUN_REMINDERS.bat\" quiet" /sc daily /st 09:00 /f
schtasks /create /tn "AuraERP Reminders 1700" /tr "\"%HERE%RUN_REMINDERS.bat\" quiet" /sc daily /st 17:00 /f
echo.
echo Done. To remove later: schtasks /delete /tn "AuraERP Reminders 0900" /f  (and 1700)
pause
