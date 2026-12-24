@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
if not exist ".tmp\" mkdir ".tmp" 2>nul
if not exist ".tmp\" goto notemp
for %%D in (".tmp") do set "attrs=%%~aD"
if not "%attrs:l=%"=="%attrs%" goto notemp
set "setup_temp=%CD%\.tmp\setup-%RANDOM%-%RANDOM%"
mkdir "%setup_temp%" 2>nul || goto notemp
call :setup
set "setup_result=%errorlevel%"
rd /s /q "%setup_temp%"
if exist "%setup_temp%\" (
  echo JMFolio could not clean up "%setup_temp%".
  goto fail
)
rd ".tmp" 2>nul
if not "%setup_result%"=="0" goto fail
".venv\Scripts\python.exe" folio.py %*
if errorlevel 1 goto fail
exit /b

rem Creates the virtual environment and installs dependencies. Temporary
rem files stay in .tmp inside this folder and pip keeps no download cache.
:setup
setlocal
set "TMPDIR=%setup_temp%"
set "TEMP=%setup_temp%"
set "TMP=%setup_temp%"
set "PIP_NO_CACHE_DIR=1"
type nul > "%TMP%\write-test" || (
  echo JMFolio cannot write to its setup folder "%TMP%".
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>nul || goto nopy
  py -3 -m venv .venv
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -c "import PIL, openpyxl" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install "Pillow>=10,<14" "openpyxl>=3.1,<4"
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -c "import tesserocr" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --only-binary=:all: "tesserocr>=2.13,<3"
  if errorlevel 1 echo Automatic OCR setup failed. JMFolio will open with manual screenshot entry available.
)
".venv\Scripts\python.exe" -c "import tkinterdnd2" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --only-binary=:all: "tkinterdnd2>=0.7,<1"
  if errorlevel 1 echo Drag and drop setup failed. JMFolio will open; use Import files to add comics.
)
".venv\Scripts\python.exe" -c "import boto3, keyring, Crypto" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install "boto3>=1.38,<2" "keyring>=25,<27" "pycryptodome>=3.15,<5"
  if errorlevel 1 echo R2 setup failed. The local library remains available.
)
".venv\Scripts\python.exe" -c "import jmcomic, sys; from pathlib import Path; sys.exit(('jmcomic==' + jmcomic.__version__) not in Path('requirements.txt').read_text(encoding='utf-8').splitlines())" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --only-binary=:all: -c requirements.txt jmcomic
  if errorlevel 1 echo JM setup failed. JMFolio will open; JM search and downloads stay unavailable.
)
exit /b 0

:nopy
echo Install Python 3.10 or newer from python.org with the Windows py launcher and Tk support.
exit /b 1
:notemp
echo JMFolio could not prepare its .tmp folder. Check the program folder and its write permissions.
:fail
pause
exit /b 1
