@echo off
rem Dev shim: run the capstan CLI from source (the installed builds ship capstan-cli.exe).
"%LOCALAPPDATA%\Programs\Python\Python314\python.exe" "%~dp0app\capstan_cli.py" %*
