@echo off
REM ============================================================================
REM Atlas dev environment setup (Windows)
REM
REM  - Creates/reuses a venv in the project root
REM  - Installs dev tools (pytest, ruff, black, flake8)
REM  - Installs PyQt6 (Python 3.12+)
REM  - Installs PyInstaller for building portable executables
REM ============================================================================

setlocal EnableDelayedExpansion

set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..") do set "PROJECT_ROOT=%%~fI"
set "VENV_PATH=%PROJECT_ROOT%\venv"

REM ---------------------------------------------------------------------------
REM 1. Create venv if it doesn't exist
REM ---------------------------------------------------------------------------
if not exist "%VENV_PATH%\Scripts\activate.bat" (
    echo Creating new virtual environment...
    python -m venv "%VENV_PATH%"
    if errorlevel 1 (
        echo ERROR: Failed to create virtual environment.
        echo Make sure Python 3.12+ is installed and on PATH.
        exit /b 1
    )
) else (
    echo Existing virtual environment found.
)

REM ---------------------------------------------------------------------------
REM 2. Activate
REM ---------------------------------------------------------------------------
echo Activating virtual environment...
call "%VENV_PATH%\Scripts\activate.bat"

REM ---------------------------------------------------------------------------
REM 3. Upgrade pip
REM ---------------------------------------------------------------------------
echo Upgrading pip...
python -m pip install --upgrade pip --quiet

REM ---------------------------------------------------------------------------
REM 4. Install dev tools (pytest, ruff, black, flake8, pytest-qt)
REM ---------------------------------------------------------------------------
echo Installing dev tools...
python -m pip install --quiet -e "%PROJECT_ROOT%[dev]"
if errorlevel 1 (
    echo WARNING: Some dev tools could not be installed on this Python version.
    echo          Linting and testing may be limited. Continuing setup...
)

REM ---------------------------------------------------------------------------
REM 5. Install PyQt6
REM ---------------------------------------------------------------------------
echo Installing PyQt6...
python -m pip install --quiet "PyQt6>=6.8"
if errorlevel 1 (
    echo ERROR: Failed to install PyQt6. Make sure Python 3.12+ is active.
    exit /b 1
)

REM ---------------------------------------------------------------------------
REM 6. Install PyInstaller for building portable executables
REM ---------------------------------------------------------------------------
echo Installing PyInstaller...
python -m pip install --quiet "pyinstaller>=6.0"
if errorlevel 1 (
    echo WARNING: PyInstaller installation failed.
    echo You can install it manually: pip install pyinstaller
)

REM ---------------------------------------------------------------------------
REM Done
REM ---------------------------------------------------------------------------
echo.
echo ============================================================
echo  Dev environment ready!
echo  Venv: %VENV_PATH%
for /f %%V in ('python -c "import sys; print(sys.version.split()[0])"') do echo  Python: %%V
for /f %%Q in ('python -c "import importlib.util; print('PyQt6' if importlib.util.find_spec('PyQt6') else 'None')"') do echo  Qt binding: %%Q
echo ============================================================
echo.
echo ============================================================
echo.
echo  HOW TO ACTIVATE THE VIRTUAL ENVIRONMENT:
echo.
echo  If you are in COMMAND PROMPT (cmd.exe) -- use this:
echo    %VENV_PATH%\Scripts\activate.bat
echo.
echo  If you are in POWERSHELL -- use this:
echo    First run ONCE to allow scripts (no admin needed):
echo      Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
echo    Then activate:
echo      %VENV_PATH%\Scripts\Activate.ps1
echo.
echo  NOTE: Do NOT run Activate.ps1 from cmd.exe -- it will open in Notepad.
echo        Use activate.bat in cmd.exe instead.
echo.
endlocal