@echo off
rem Offline reader loaded by 64-bit Python, separate from the 32-bit video exporter.
setlocal
if not defined VSCMD_VER call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvarsall.bat" x64 >nul || exit /b 1
cd /d %~dp0
cl /nologo /std:c11 /O2 /W4 /MT /LD replay_index.c /Fe:replay_index.dll
