@echo off
rem V4C-TUNER GUI -> exe build
rem Requires Python 3.8+ (python.org installer, "Add to PATH" checked)
cd /d %~dp0
python -m pip install --upgrade pyserial pyinstaller
python -m PyInstaller --onefile --noconsole --clean --name V4C-TUNER V4C-TUNER_GUI.py
echo.
echo Done: dist\V4C-TUNER.exe
pause
