@echo off
cd /d "%~dp0"
echo RP2350B を MZ-2000 から外し、BOOT を押しながら USB をつないでください
echo EMM のスロット 0 から上書きします
pause
"picotool.exe" load -v -x PMV-TEST.bin -t bin -o 0x10280000
pause
