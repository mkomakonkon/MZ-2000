@echo off
rem ------------------------------------------------------------
rem  smf2pmm_gui.exe build (MIDI -> PMM converter, GUI)
rem  Put this file in the same folder as smf2pmm_gui.pyw,
rem  smf2pmm.py and v4c2pmk.py, then double-click it.
rem  Result: smf2pmm_gui.exe in this folder (single file,
rem  no Python needed on the PC that runs it).
rem ------------------------------------------------------------
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller tkinterdnd2
if errorlevel 1 goto err

python -m PyInstaller --noconfirm --onefile --windowed --name smf2pmm_gui ^
  --paths . --hidden-import smf2pmm --hidden-import v4c2pmk ^
  --collect-all tkinterdnd2 smf2pmm_gui.pyw
if errorlevel 1 goto err

copy /y dist\smf2pmm_gui.exe . >nul
echo.
echo OK: smf2pmm_gui.exe
pause
exit /b 0

:err
echo.
echo *** build failed ***
pause
exit /b 1
