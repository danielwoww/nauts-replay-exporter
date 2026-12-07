@echo off
rem Build the 32-bit proxy xinput1_3.dll with the VS 2022 x86 toolchain.
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvarsall.bat" x86 >nul || exit /b 1
cd /d %~dp0
cl /nologo /O1 /W3 /GS- /MT /LD nauts_export.c /Fe:xinput1_3.dll /link kernel32.lib user32.lib shell32.lib ole32.lib
