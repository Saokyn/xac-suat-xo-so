@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>&1
if errorlevel 1 (
    echo.
    echo May chua co Python trong PATH.
    echo Hay cai Python 3.12 tu https://www.python.org/downloads/
    echo Khi cai, nho danh dau "Add python.exe to PATH".
    echo Sau do chay lai file nay.
    echo.
    pause
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    echo Dang tao moi truong ao .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo Khong tao duoc venv. Kiem tra lai ban cai Python.
        pause
        exit /b 1
    )
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo Cai thu vien that bai.
    pause
    exit /b 1
)
echo.
echo Mo ung dung XSXS ...
python xsxs.py
