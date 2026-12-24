@echo off
rem Installs the two optional Python packages: hidapi (USB access) and Pillow (screen pictures).
rem Needs internet. The driver also works without them, with fewer features.
setlocal EnableExtensions
cd /d "%~dp0"
rem ---- find Python (Anaconda/Miniconda first, then the py launcher, then python on PATH) ----
set "CONDA_ROOT="
for %%R in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%LOCALAPPDATA%\anaconda3" "%LOCALAPPDATA%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniconda3" "C:\anaconda3" "D:\anaconda3" "C:\ProgramData\Anaconda3") do (
  if not defined CONDA_ROOT if exist "%%~R\python.exe" set "CONDA_ROOT=%%~R"
)
if defined CONDA_ROOT (
  if exist "%CONDA_ROOT%\Scripts\activate.bat" call "%CONDA_ROOT%\Scripts\activate.bat" "%CONDA_ROOT%" >nul 2>nul
  set PY="%CONDA_ROOT%\python.exe"
  set PYW="%CONDA_ROOT%\pythonw.exe"
  goto check
)
where py >nul 2>nul && (set "PY=py -3" & set "PYW=pyw -3" & goto check)
where python >nul 2>nul && (set "PY=python" & set "PYW=pythonw" & goto check)
goto nopython
:check
%PY% -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 7) else 1)" >nul 2>nul
if errorlevel 1 goto nopython
goto found
:nopython
echo.
echo [GK87Pro] A usable Python 3 (version 3.7 or newer, with tkinter) was not found.
echo Install Python 3 from https://www.python.org/downloads/
echo   - during setup, tick "Add python.exe to PATH" and keep "tcl/tk and IDLE" selected,
echo or install Anaconda, then run this file again.
echo.
pause
exit /b 1
:found
echo [GK87Pro] Installing optional packages:
echo   hidapi = more reliable USB access
echo   Pillow = picture resize / dimming / calendar cards for the screen module
%PY% -m pip install --upgrade hidapi pillow
echo.
echo [GK87Pro] Done. If you saw an error above, the program still works:
echo   USB falls back to the built-in Windows access, and the screen page can still send original files.
pause
