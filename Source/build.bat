@echo off
chcp 936 >nul
cd /d "%~dp0"

set "BUILDDIR=.pybuild"
set "DISTDIR=dist"
set "ICONPATH=%~dp0app.ico"

echo ============================================
echo    WorkBuddySwitch  构建脚本
echo ============================================
echo.

echo [1/5] 清理旧构建缓存...
if exist %BUILDDIR% rd /s /q %BUILDDIR%
if exist %DISTDIR% rd /s /q %DISTDIR%
if exist __pycache__ rd /s /q __pycache__
del /q *.spec 2>nul
echo     完成
echo.

echo [2/5] 检查图标 app.ico...
if not exist "%ICONPATH%" (
    echo     [错误] 缺少 app.ico, 无法打包带图标的 exe
    echo     请把 app.ico 放回本脚本同目录
    pause
    exit /b 1
)
echo     app.ico 已就绪
echo     路径: %ICONPATH%
echo.

echo [3/5] 检查 PyInstaller...
python -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo     未安装, 正在安装...
    python -m pip install pyinstaller
) else (
    echo     已安装
)
echo.

echo [4/5] 开始打包 WorkBuddySwitch.exe ...
echo     图标: %ICONPATH%
pyinstaller --onefile --console --name WorkBuddySwitch --icon "%ICONPATH%" --distpath "%DISTDIR%" --workpath "%BUILDDIR%" --specpath "%BUILDDIR%" --clean --noconfirm wb_switch.py
if errorlevel 1 (
    echo.
    echo [失败] 打包出错, 请把上面的报错信息贴出来
    pause
    exit /b 1
)
echo.

echo [5/5] 检查产物...
if not exist "%DISTDIR%\WorkBuddySwitch.exe" (
    echo     [失败] 未找到 exe
    pause
    exit /b 1
)

echo.
echo ============================================
echo   构建完成
echo ============================================
echo   产物: %DISTDIR%\WorkBuddySwitch.exe
echo   说明: dist 目录只有这一个文件, 不再复制其它东西
echo.
echo   若 exe 图标显示仍是旧的, 那是 Windows 图标缓存:
echo     把 exe 复制到一个全新空文件夹再看,
echo     或重启资源管理器 explorer.exe
echo ============================================
echo.
echo   dist 目录内容:
dir /b "%DISTDIR%"
echo ============================================
pause
