@echo off
REM ============================================================
REM  Developer only: TRY the update Claude prepared, before publishing.
REM  Opens the "pending" version from a separate folder.
REM  Your tool folder is not changed and nothing is published.
REM  When it looks good, double-click the receive-update bat to publish.
REM ============================================================
if not exist "%~dp0magic\__main__.py" goto notool
call "%~dp0run_magic.bat" try
exit /b

:notool
echo  [ERROR] Put this file inside the tool folder (next to run_magic.bat).
pause
exit /b 1
