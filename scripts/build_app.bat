@echo off
setlocal
cd /d "%~dp0\.."

echo ==^> Building React frontend...
call npm --prefix frontend ci
if errorlevel 1 call npm --prefix frontend install
call npm --prefix frontend run build

echo ==^> Packaging standalone Windows executable with PyInstaller...
.venv\Scripts\pyinstaller --noconfirm --clean packaging\opentransfer.spec

copy /Y dist\OpenTransfer.exe dist\OpenTransfer-Windows-x64.exe >nul
echo ==^> Done! Artifact: dist\OpenTransfer-Windows-x64.exe
