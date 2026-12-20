@echo off
chcp 65001 > nul
rem ============================================================
rem  ATP-TUNER（MIC-TUNER 込み）を exe にする（Windowsで実行）
rem  できあがり: dist\ATP-TUNER.exe
rem  ATP-TUNER_GUI.py と mic_tuner.py を同じフォルダに置くこと
rem ============================================================
cd /d "%~dp0"

echo [1/2] 必要なパッケージを入れています...
python -m pip install --upgrade pyinstaller pyserial numpy sounddevice
if errorlevel 1 goto err

echo [2/2] exe を作っています（1〜2分かかります）...
python -m PyInstaller --onefile --noconsole --clean --name ATP-TUNER --hidden-import mic_tuner ATP-TUNER_GUI.py
if errorlevel 1 goto err

echo.
echo できました: dist\ATP-TUNER.exe
pause
exit /b 0

:err
echo.
echo エラーで止まりました。上のメッセージを確認してください。
pause
exit /b 1
