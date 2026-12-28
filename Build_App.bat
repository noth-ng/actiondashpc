@echo off
cd /d "%~dp0"
taskkill /f /im ActionDashPC.exe >nul 2>&1
rem Cho tien trinh thoat han de Windows nha khoa tep .db
timeout /t 2 /nobreak >nul

set "BAK=%TEMP%\ActionDash_Bak"
if not exist "%BAK%" mkdir "%BAK%"
rem Sao luu CA tep -wal va -shm: o che do WAL, du lieu moi nhat nam trong usage_log.db-wal.
rem Ban cu chi chep *.db nen moi lan dong goi lai co the mat du lieu gan nhat.
copy /y "dist\ActionDashPC\*.db" "%BAK%\" >nul 2>&1
copy /y "dist\ActionDashPC\*.db-wal" "%BAK%\" >nul 2>&1
copy /y "dist\ActionDashPC\*.db-shm" "%BAK%\" >nul 2>&1
copy /y "dist\ActionDashPC\*.json" "%BAK%\" >nul 2>&1
if exist "dist\ActionDashPC\favicons" xcopy /e /i /y /q "dist\ActionDashPC\favicons" "%BAK%\favicons" >nul 2>&1
if exist "dist\ActionDashPC\app_icons" xcopy /e /i /y /q "dist\ActionDashPC\app_icons" "%BAK%\app_icons" >nul 2>&1
if exist "dist\ActionDashPC\backups" xcopy /e /i /y /q "dist\ActionDashPC\backups" "%BAK%\backups" >nul 2>&1

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

set "EXTRA="
if exist "C:\Windows\System32\mfc140u.dll" set "EXTRA=--add-binary=C:\Windows\System32\mfc140u.dll;."
for /f "delims=" %%i in ('"%PY%" -c "import os, pywin32_system32; print(os.path.dirname(pywin32_system32.__file__))" 2^>nul') do set "EXTRA=%EXTRA% --add-binary=%%i\*.dll;."

"%PY%" -m PyInstaller --noconfirm --clean --onedir --windowed --name "ActionDashPC" --icon="app.ico" --add-data "app.ico;." --hidden-import=openpyxl --collect-submodules=openpyxl --hidden-import=PIL._tkinter_finder %EXTRA% main.py
set "BUILD_ERR=%ERRORLEVEL%"

rem Luon khoi phuc du lieu, ke ca khi dong goi loi (thu muc dist co the da bi xoa)
if not exist "dist\ActionDashPC" mkdir "dist\ActionDashPC"
xcopy /e /i /y /q "%BAK%\*" "dist\ActionDashPC\" >nul 2>&1
rem xcopy: 0 = ok, 1 = khong co tep nao (lan dau dong goi), >=4 = loi that su
if errorlevel 4 (
    echo.
    echo [CANH BAO] Khong khoi phuc duoc du lieu. Ban sao luu van con tai: %BAK%
    pause
    exit /b 1
)
rmdir /s /q "%BAK%" >nul 2>&1

if not "%BUILD_ERR%"=="0" (
    echo.
    echo [LOI] Dong goi that bai ^(ma loi %BUILD_ERR%^). Du lieu da duoc giu nguyen.
    pause
    exit /b %BUILD_ERR%
)

start "" /d "%~dp0dist\ActionDashPC" "ActionDashPC.exe" --minimized
echo.
echo Dong goi xong va da mo lai ActionDashPC!
pause
