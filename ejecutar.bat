@echo off
chcp 65001 > nul
setlocal

echo ============================================================
echo   Extractor de Facturas PDF
echo ============================================================
echo.

REM --- Verificar que Python esté instalado ---
python --version > nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python no está instalado o no está en el PATH.
    echo         Descarga Python desde https://www.python.org/downloads/
    echo         Asegúrate de marcar "Add Python to PATH" al instalar.
    goto :error
)

REM --- Moverse a la carpeta del script (por si se ejecuta desde otro lado) ---
cd /d "%~dp0"

REM --- Crear entorno virtual si no existe ---
if not exist ".venv\Scripts\activate.bat" (
    echo [INFO] Creando entorno virtual por primera vez...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno virtual.
        goto :error
    )
    echo [INFO] Entorno virtual creado.
    echo.

    REM --- Instalar dependencias solo en la primera vez ---
    echo [INFO] Instalando dependencias ^(esto puede tardar unos minutos^)...
    call .venv\Scripts\activate.bat
    python -m pip install --upgrade pip --quiet
    pip install -r requirements.txt --quiet
    if errorlevel 1 (
        echo [ERROR] Error al instalar dependencias.
        goto :error
    )
    echo [INFO] Dependencias instaladas correctamente.
    echo.
) else (
    call .venv\Scripts\activate.bat
)

REM --- Ejecutar el orquestador ---
echo [INFO] Iniciando procesamiento...
echo.
python main.py
if errorlevel 1 (
    echo.
    echo [ERROR] El script terminó con errores. Revisa los logs en la carpeta "logs\".
    goto :error
)

echo.
echo [OK] Proceso completado. Revisa los resultados en la carpeta "Reportes\".
goto :end

:error
echo.
pause
exit /b 1

:end
echo.
pause
exit /b 0
