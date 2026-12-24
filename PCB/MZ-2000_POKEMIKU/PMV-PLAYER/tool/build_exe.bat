@echo off
rem  pmv_gui.exe build (movie + PMM song -> PMV data, GUI)
rem  Put this file in the same folder as pmv_gui.pyw, pmv_core.py, pmv_video.py, pmv_sound.py
cd /d "%~dp0"

python -m pip install --upgrade pyinstaller tkinterdnd2 opencv-python numpy pillow av
if errorlevel 1 goto err

python -m PyInstaller --noconfirm --onefile --windowed --name pmv_gui ^
  --paths . --hidden-import pmv_core --hidden-import pmv_video --hidden-import pmv_sound ^
  --collect-all tkinterdnd2 pmv_gui.pyw
if errorlevel 1 goto err

copy /y dist\pmv_gui.exe . >nul
echo.
echo OK: pmv_gui.exe
pause
exit /b 0

:err
echo.
echo *** build failed ***
pause
exit /b 1
