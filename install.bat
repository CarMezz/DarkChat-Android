@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title DarkChat - установка
echo ============================================
echo   DarkChat: установка всего необходимого
echo ============================================
echo.

for %%F in (darkchat.py tg_bot.py mcp_client.py stt.py local_tools.py vault.py tokens.py themes.py tray.py assets\flame_mask.png assets\darkchat.ico) do (
  if not exist "%%F" (
    echo [ОШИБКА] Рядом с install.bat нет файла %%F
    echo Положи все файлы .py и папку assets из архива DarkChat в эту же папку и запусти снова.
    pause
    exit /b 1
  )
)

echo [1/4] Проверяю Python 3.10 или новее...
call :findpy
if not defined PY (
  echo Python не найден, устанавливаю. Это может занять пару минут...
  call :installpy
  call :findpy
  if not defined PY call :findpy_path
)
if not defined PY (
  echo.
  echo [ОШИБКА] Не удалось найти Python после установки.
  echo Закрой это окно и запусти install.bat ещё раз, либо установи Python с python.org
  echo и обязательно поставь галочку Add Python to PATH.
  pause
  exit /b 1
)
echo Найден: %PY%

echo.
echo [2/4] Устанавливаю библиотеки Python...
%PY% -m pip install --upgrade pip >nul 2>&1
%PY% -m pip install customtkinter requests mcp
if errorlevel 1 (
  echo [ОШИБКА] Не удалось установить библиотеки. Проверь интернет и запусти снова.
  pause
  exit /b 1
)
echo.
echo Иконка окна, значок в трее и темы оформления (pystray, Pillow)...
%PY% -m pip install pystray pillow
if errorlevel 1 echo [ВНИМАНИЕ] Не поставились pystray/Pillow: программа запустится, но без иконки в трее и со стандартным значком.
echo.
echo Голосовые из Telegram распознаются локально через faster-whisper.
echo Это необязательно. Модель скачается при первом голосовом сообщении.
choice /c YN /m "Установить faster-whisper"
if errorlevel 2 goto novoice
%PY% -m pip install faster-whisper
:novoice

echo.
echo [3/4] Проверяю Node.js, он нужен для MCP-серверов файлов и браузера...
where npx >nul 2>&1
if errorlevel 1 (
  where winget >nul 2>&1
  if errorlevel 1 (
    echo winget не найден. Установи Node.js LTS вручную с https://nodejs.org и запусти install.bat снова.
  ) else (
    echo Устанавливаю Node.js, может появиться окно с запросом прав...
    winget install -e --id OpenJS.NodeJS.LTS --silent --accept-package-agreements --accept-source-agreements
  )
) else (
  echo Node.js уже установлен.
)
if not exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" if not exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" if not exist "%LocalAppData%\Google\Chrome\Application\chrome.exe" echo Совет: для управления браузером нужен Google Chrome, установи его с google.com/chrome

echo.
echo [4/4] Создаю рабочую папку и ярлыки запуска...
if not exist "%USERPROFILE%\DarkChat-workspace" mkdir "%USERPROFILE%\DarkChat-workspace"

> run.bat echo @echo off
>> run.bat echo cd /d "%%~dp0"
>> run.bat echo set "PATH=%%ProgramFiles%%\nodejs;%%APPDATA%%\npm;%%PATH%%"
>> run.bat echo start "" %PYW% darkchat.py

> run-debug.bat echo @echo off
>> run-debug.bat echo cd /d "%%~dp0"
>> run-debug.bat echo set "PATH=%%ProgramFiles%%\nodejs;%%APPDATA%%\npm;%%PATH%%"
>> run-debug.bat echo %PY% darkchat.py
>> run-debug.bat echo pause

powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\DarkChat.lnk'); $s.TargetPath='%~dp0run.bat'; $s.WorkingDirectory='%~dp0'; $s.WindowStyle=7; $s.IconLocation='%~dp0assets\darkchat.ico'; $s.Save()"

echo.
echo ============================================
echo   Готово! На рабочем столе появился ярлык DarkChat (с иконкой пламени).
echo   Если программа вылетает, запусти run-debug.bat и пришли текст ошибки.
echo ============================================
echo.
choice /c YN /m "Запустить DarkChat сейчас"
if errorlevel 2 exit /b 0
call run.bat
exit /b 0


:findpy
set "PY="
set "PYW="
py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 (
  set "PY=py -3"
  set "PYW=pyw -3"
  exit /b 0
)
python -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if not errorlevel 1 (
  set "PY=python"
  set "PYW=pythonw"
)
exit /b 0


:findpy_path
for %%V in ("%LocalAppData%\Programs\Python\Python313\python.exe" "%LocalAppData%\Programs\Python\Python312\python.exe" "%ProgramFiles%\Python312\python.exe") do (
  if not defined PY if exist "%%~V" (
    set "PY="%%~V""
    set "PYW="%%~dpVpythonw.exe""
  )
)
exit /b 0


:installpy
where winget >nul 2>&1
if not errorlevel 1 (
  winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
  exit /b 0
)
echo winget не найден, скачиваю установщик с python.org...
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile '%TEMP%\py_setup.exe'"
"%TEMP%\py_setup.exe" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_pip=1 Include_tcltk=1
exit /b 0
