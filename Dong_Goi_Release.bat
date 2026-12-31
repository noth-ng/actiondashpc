@echo off
rem Tao tep .zip sach (khong kem du lieu ca nhan) de dang len GitHub Releases hoac gui cho moi nguoi.
rem Dong goi vao thu muc rieng nen KHONG dong app dang chay va khong dung toi dist\ActionDashPC.
rem Cach dung: nhap dup, hoac chay  Dong_Goi_Release.bat 1.2
setlocal
cd /d "%~dp0"

set "VER=%~1"
if "%VER%"=="" set /p "VER=Nhap so phien ban (vi du 1.2): "
if "%VER%"=="" set "VER=1.2"
echo(%VER%| findstr /r /x "[0-9][0-9.]*" >nul
if errorlevel 1 (
    echo [LOI] So phien ban chi gom chu so va dau cham, vi du 1.2
    goto :fail
)

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

set "TMPDIR=release\_tmp"
set "APPDIR=%TMPDIR%\ActionDashPC"
set "ZIPNAME=ActionDashPC_v%VER%_Win64"
if exist "release\_tmp" rmdir /s /q "release\_tmp"
if exist "release\_tmp" (
    echo [LOI] Khong xoa duoc release\_tmp. Hay dong app hoac cua so dang mo thu muc do.
    goto :fail
)
mkdir "release\_tmp"

set "EXTRA="
if exist "C:\Windows\System32\mfc140u.dll" set "EXTRA=--add-binary=C:\Windows\System32\mfc140u.dll;."
for /f "delims=" %%i in ('"%PY%" -c "import os, pywin32_system32; print(os.path.dirname(pywin32_system32.__file__))" 2^>nul') do set "EXTRA=%EXTRA% --add-binary=%%i\*.dll;."

echo Dang dong goi ActionDashPC v%VER%, vui long cho...
"%PY%" -m PyInstaller --noconfirm --clean --log-level WARN --onedir --windowed --name "ActionDashPC" --distpath "%TMPDIR%" --workpath "%TMPDIR%\build" --specpath "%TMPDIR%" --icon="%~dp0app.ico" --add-data "%~dp0app.ico;." --hidden-import=openpyxl --collect-submodules=openpyxl --hidden-import=PIL._tkinter_finder %EXTRA% main.py
if errorlevel 1 (
    echo [LOI] Dong goi that bai.
    goto :fail
)
if not exist "%APPDIR%\ActionDashPC.exe" (
    echo [LOI] Khong thay ActionDashPC.exe sau khi dong goi.
    goto :fail
)

copy /y "HUONG_DAN.txt" "%APPDIR%\" >nul
if errorlevel 1 (
    echo [LOI] Khong chep duoc HUONG_DAN.txt
    goto :fail
)

rem Chan cuoi: tuyet doi khong dong goi lich su su dung may
for %%f in ("%APPDIR%\*.db" "%APPDIR%\*.db-*" "%APPDIR%\*.json" "%APPDIR%\*.log") do (
    echo [LOI] Phat hien du lieu ca nhan: %%f
    goto :fail
)

echo Dang nen...
"%PY%" -c "import shutil,sys; shutil.make_archive(sys.argv[1],'zip',sys.argv[2],'ActionDashPC')" "release\%ZIPNAME%" "%TMPDIR%"
if errorlevel 1 (
    echo [LOI] Nen that bai.
    goto :fail
)
rmdir /s /q "release\_tmp" >nul 2>&1

echo.
echo Xong! Tep de chia se: %~dp0release\%ZIPNAME%.zip
if "%~1"=="" (
    explorer /select,"%~dp0release\%ZIPNAME%.zip"
    pause
)
exit /b 0

:fail
if "%~1"=="" pause
exit /b 1
