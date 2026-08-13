@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "CPYTHON=%LocalAppData%\Programs\Python\Python312\python.exe"
if exist ".venv\Scripts\python.exe" goto :install
if exist "%CPYTHON%" (
    "%CPYTHON%" -m venv .venv
) else (
    py -3.12 -m venv .venv
)
if errorlevel 1 goto :error

:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :error
echo.
echo 安装完成。现在可以双击“启动 AllConnect.vbs”。
pause
exit /b 0

:error
echo.
echo 安装失败，请检查 Python 和网络连接。
pause
exit /b 1
