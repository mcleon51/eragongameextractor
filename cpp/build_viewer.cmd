@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
if errorlevel 1 exit /b 1
if not exist build mkdir build
cl /std:c++17 /EHsc /O2 /W4 /utf-8 /DUNICODE /D_UNICODE /DNOMINMAX /Fo:build\ viewer.cpp /link /OUT:eragon_viewer.exe opengl32.lib comctl32.lib comdlg32.lib user32.lib gdi32.lib
