@echo off
setlocal enabledelayedexpansion

set "ROOT_DIR=%~dp0"
set "IS_CLI=0"
if not "%~1"=="" set "IS_CLI=1"

:: Configurar tamaño de ventana por defecto (120 columnas x 40 lineas) solo en modo TUI interactivo
if "%IS_CLI%"=="0" (
    title Blackboard CLI - AI Study Notebook Sync
    mode con: cols=120 lines=40 >nul 2>&1
)

set "PY_CMD="

:: 1. Probar py -3
py -3 -c "import sys" >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3"
    goto :run
)

:: 2. Probar python en PATH
python -c "import sys" >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=python"
    goto :run
)

:: 3. Buscar en rutas habituales de Windows (pythoncore, Programs, ProgramFiles, etc.)
for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-*") do (
    if exist "%%~D\python.exe" (
        "%%~D\python.exe" -c "import sys" >nul 2>&1
        if not errorlevel 1 (
            set "PY_CMD="%%~D\python.exe""
            goto :run
        )
    )
)

if exist "%LOCALAPPDATA%\Python\bin\python.exe" (
    "%LOCALAPPDATA%\Python\bin\python.exe" -c "import sys" >nul 2>&1
    if not errorlevel 1 (
        set "PY_CMD="%LOCALAPPDATA%\Python\bin\python.exe""
        goto :run
    )
)

for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
    if exist "%%~D\python.exe" (
        "%%~D\python.exe" -c "import sys" >nul 2>&1
        if not errorlevel 1 (
            set "PY_CMD="%%~D\python.exe""
            goto :run
        )
    )
)

for /d %%D in ("%ProgramFiles%\Python*") do (
    if exist "%%~D\python.exe" (
        "%%~D\python.exe" -c "import sys" >nul 2>&1
        if not errorlevel 1 (
            set "PY_CMD="%%~D\python.exe""
            goto :run
        )
    )
)

for /d %%D in ("%ProgramFiles(x86)%\Python*") do (
    if exist "%%~D\python.exe" (
        "%%~D\python.exe" -c "import sys" >nul 2>&1
        if not errorlevel 1 (
            set "PY_CMD="%%~D\python.exe""
            goto :run
        )
    )
)

for /d %%D in ("C:\Python*") do (
    if exist "%%~D\python.exe" (
        "%%~D\python.exe" -c "import sys" >nul 2>&1
        if not errorlevel 1 (
            set "PY_CMD="%%~D\python.exe""
            goto :run
        )
    )
)

for /d %%D in ("%USERPROFILE%\anaconda3", "%USERPROFILE%\miniconda3") do (
    if exist "%%~D\python.exe" (
        "%%~D\python.exe" -c "import sys" >nul 2>&1
        if not errorlevel 1 (
            set "PY_CMD="%%~D\python.exe""
            goto :run
        )
    )
)

:run
if "%PY_CMD%"=="" goto :not_found

if exist "%ROOT_DIR%.venv\Scripts\python.exe" goto :execute_venv

echo [*] Configurando entorno virtual aislado (.venv)...
echo [*] Esto se realiza solo una vez y no dejara residuos en tu sistema.
echo.

%PY_CMD% -m venv "%ROOT_DIR%.venv"
if errorlevel 1 (
    echo [!] No se pudo crear el entorno virtual automaticamente.
    echo [!] Ejecutando con el Python del sistema...
    %PY_CMD% "%ROOT_DIR%src\cli.py" %*
    set "EXIT_CODE=%errorlevel%"
    goto :finish
)

echo [*] Instalando librerias necesarias en .venv...
"%ROOT_DIR%.venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
if exist "%ROOT_DIR%src\requirements.txt" (
    "%ROOT_DIR%.venv\Scripts\python.exe" -m pip install -r "%ROOT_DIR%src\requirements.txt"
) else (
    "%ROOT_DIR%.venv\Scripts\python.exe" -m pip install -r "%ROOT_DIR%requirements.txt"
)
if errorlevel 1 (
    echo [X] Error al instalar las dependencias en .venv.
    if "%IS_CLI%"=="0" pause
    exit /b 1
)

echo [*] Preparando navegador para inicio de sesion (Playwright)...
"%ROOT_DIR%.venv\Scripts\python.exe" -m playwright install chromium

echo.
echo [v] Entorno virtual listo. Iniciando Blackboard CLI...
echo.

:execute_venv
if "%IS_CLI%"=="0" mode con: cols=120 lines=40 >nul 2>&1
"%ROOT_DIR%.venv\Scripts\python.exe" "%ROOT_DIR%src\cli.py" %*
set "EXIT_CODE=%errorlevel%"

:finish
if "%IS_CLI%"=="0" (
    if not "%EXIT_CODE%"=="0" (
        echo.
        pause
    )
)
exit /b %EXIT_CODE%

:not_found

echo.
echo ========================================================
echo   Blackboard CLI - Error al iniciar Python
echo ========================================================
echo.
echo Windows no pudo ejecutar Python automaticamente.
echo.
echo MOTIVO MAS FRECUENTE EN WINDOWS 10/11:
echo   Los "Alias de ejecucion de aplicaciones" de Microsoft Store
echo   estan interceptando el comando python.
echo.
echo PASOS PARA SOLUCIONARLO EN 1 MINUTO:
echo   1. Abre el menu Inicio y escribe:
echo      "Alias de ejecucion de aplicaciones"
echo   2. Desactiva (OFF) los dos interruptores que dicen:
echo      - Instalador de la aplicacion de Python (python.exe)
echo      - Instalador de la aplicacion de Python (python3.exe)
echo   3. Vuelve a hacer doble clic en run.bat
echo.
echo Si aun no lo tienes instalado, descargalo desde:
echo   https://www.python.org/downloads/
echo   (Asegurate de marcar la casilla "Add python.exe to PATH")
echo.
pause
