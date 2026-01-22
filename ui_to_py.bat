@echo off
REM Convert Qt Designer .ui file to Python

cd /d "%~dp0"
cd ui

pyuic6 -x ui_mainwindow.ui -o ui_mainwindow.py

cd ..

echo UI converted successfully!
