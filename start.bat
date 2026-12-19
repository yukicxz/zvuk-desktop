@echo off
cd /d "%~dp0"
if exist "node_modules\electron\dist\electron.exe" (
    start "" "node_modules\electron\dist\electron.exe" .
) else (
    echo Installing Node dependencies...
    npm install
    start "" "node_modules\electron\dist\electron.exe" .
)
