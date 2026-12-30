@echo off
rem Starts QuickCut from the code next to this file:  .\run ["project.qcut"]
rem Uses the nearest .venv, here or in a folder above, so git worktrees share the main one.
setlocal
set "DIR=%~dp0"
:look
if exist "%DIR%.venv\Scripts\python.exe" goto found
set "LAST=%DIR%"
for %%I in ("%DIR%..") do set "DIR=%%~fI\"
if not "%DIR%"=="%LAST%" goto look
echo No .venv found. Create it as described in docs\DEVELOPMENT.md. 1>&2
exit /b 1
:found
rem -P: ignore the current folder, which may be another checkout
set "PYTHONPATH=%~dp0"
"%DIR%.venv\Scripts\python.exe" -P -m quickcut %*
